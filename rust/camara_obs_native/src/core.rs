//! Núcleo puro de composición RGBA/Chroma y contornos animados sin dependencias de Python.

use std::f32::consts::TAU;
use std::sync::OnceLock;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum AnimationMode {
    Static,
    Rainbow,
    RainbowWave,
    Breathing,
}

impl AnimationMode {
    pub fn parse(value: &str) -> Result<Self, String> {
        match value {
            "static" => Ok(Self::Static),
            "rainbow" => Ok(Self::Rainbow),
            "rainbow_wave" => Ok(Self::RainbowWave),
            "breathing" => Ok(Self::Breathing),
            other => Err(format!("Modo de animación no soportado: '{other}'")),
        }
    }
}

#[derive(Clone, Copy, Debug)]
pub struct ComposeParams {
    pub outline_enabled: bool,
    pub color_rgb: [u8; 3],
    pub thickness: f32,
    pub opacity: f32,
    pub glow_radius: f32,
    pub glow_intensity: f32,
    pub animation_mode: AnimationMode,
    pub animation_speed: f32,
    pub elapsed_s: f32,
    pub premultiplied_alpha: bool,
}

#[inline]
fn wrap01(x: f32) -> f32 {
    x - x.floor()
}

#[inline]
fn hsv_to_rgb(h: f32, s: f32, v: f32) -> [u8; 3] {
    let h_wrapped = wrap01(h) * 6.0;
    let i = h_wrapped as i32;
    let f = h_wrapped - (i as f32);
    let p = v * (1.0 - s);
    let q = v * (1.0 - s * f);
    let t = v * (1.0 - s * (1.0 - f));

    let (r, g, b) = match i {
        0 => (v, t, p),
        1 => (q, v, p),
        2 => (p, v, t),
        3 => (p, q, v),
        4 => (t, p, v),
        _ => (v, p, q),
    };

    [
        (r * 255.0).round().clamp(0.0, 255.0) as u8,
        (g * 255.0).round().clamp(0.0, 255.0) as u8,
        (b * 255.0).round().clamp(0.0, 255.0) as u8,
    ]
}

fn rainbow_lut() -> &'static [[u8; 3]; 256] {
    static LUT: OnceLock<[[u8; 3]; 256]> = OnceLock::new();
    LUT.get_or_init(|| {
        let mut table = [[0u8; 3]; 256];
        for (i, slot) in table.iter_mut().enumerate() {
            *slot = hsv_to_rgb(i as f32 / 256.0, 1.0, 1.0);
        }
        table
    })
}

struct AnimState {
    uniform_rgb: Option<[u8; 3]>,
    eff_thickness: f32,
    eff_opacity: f32,
    eff_glow: f32,
    eff_glow_intensity: f32,
    wave_phase: f32,
}

#[inline]
fn compute_anim_state(params: &ComposeParams) -> AnimState {
    let (uniform_rgb, t_scale, o_scale, g_scale) = match params.animation_mode {
        AnimationMode::Static => (Some(params.color_rgb), 1.0, 1.0, 1.0),
        AnimationMode::Rainbow => {
            let hue = wrap01(params.elapsed_s * params.animation_speed * 0.25);
            (Some(hsv_to_rgb(hue, 1.0, 1.0)), 1.0, 1.0, 1.0)
        }
        AnimationMode::RainbowWave => (None, 1.0, 1.0, 1.0),
        AnimationMode::Breathing => {
            let wave = 0.5 + 0.5 * (TAU * params.animation_speed * 0.5 * params.elapsed_s).sin();
            (
                Some(params.color_rgb),
                0.8 + 0.35 * wave,
                0.45 + 0.55 * wave,
                0.4 + 0.8 * wave,
            )
        }
    };

    AnimState {
        uniform_rgb,
        eff_thickness: (params.thickness * t_scale).max(0.0),
        eff_opacity: (params.opacity * o_scale).clamp(0.0, 1.0),
        eff_glow: (params.glow_radius * g_scale).max(0.0),
        eff_glow_intensity: (params.glow_intensity * g_scale).clamp(0.0, 1.0),
        wave_phase: wrap01(params.elapsed_s * params.animation_speed * 0.35),
    }
}

#[inline]
fn effect_alpha_at(dist: f32, anim: &AnimState, enabled: bool) -> f32 {
    if !enabled {
        return 0.0;
    }
    let outline_a = if anim.eff_thickness > 0.0 && anim.eff_opacity > 0.0 {
        (anim.eff_thickness - dist + 0.5).clamp(0.0, 1.0) * anim.eff_opacity
    } else {
        0.0
    };
    let glow_a = if anim.eff_glow > 0.0 && anim.eff_glow_intensity > 0.0 {
        let g = (1.0 - (dist - anim.eff_thickness).max(0.0) / anim.eff_glow).clamp(0.0, 1.0);
        g * g * anim.eff_glow_intensity
    } else {
        0.0
    };
    let combined = outline_a.max(glow_a).clamp(0.0, 1.0);
    if combined < 0.03 {
        0.0
    } else {
        combined
    }
}

#[inline]
fn clamp_mask(raw: f32) -> f32 {
    let m = raw.clamp(0.0, 1.0);
    if m < 0.02 {
        0.0
    } else if m > 0.98 {
        1.0
    } else {
        m
    }
}

#[inline]
fn sample_effect_rgb(
    x: usize,
    y: usize,
    inv_w: f32,
    inv_h: f32,
    anim: &AnimState,
    lut: &[[u8; 3]; 256],
) -> [f32; 3] {
    let rgb = match anim.uniform_rgb {
        Some(c) => c,
        None => {
            let val = wrap01((x as f32) * inv_w + (y as f32) * inv_h + anim.wave_phase);
            let idx = (val * 255.0) as usize;
            lut[idx.min(255)]
        }
    };
    [rgb[0] as f32, rgb[1] as f32, rgb[2] as f32]
}

/// Compone la silueta + contorno animado sobre un lienzo RGBA con fondo transparente exacto.
pub fn compose_rgba_buf(
    frame_bgr: &[u8],
    mask: &[f32],
    dist: &[f32],
    width: usize,
    height: usize,
    params: &ComposeParams,
) -> Vec<u8> {
    let total = width * height;
    debug_assert_eq!(frame_bgr.len(), total * 3);
    debug_assert_eq!(mask.len(), total);
    debug_assert_eq!(dist.len(), total);

    let mut out = vec![0u8; total * 4];
    let anim = compute_anim_state(params);
    let lut = rainbow_lut();
    let inv_w = if width > 1 {
        0.5 / ((width - 1) as f32)
    } else {
        0.0
    };
    let inv_h = if height > 1 {
        0.5 / ((height - 1) as f32)
    } else {
        0.0
    };

    let max_effect_dist = if params.outline_enabled {
        anim.eff_thickness + anim.eff_glow + 1.0
    } else {
        -1.0
    };

    let n_threads = if height >= 240 { 4 } else { 1 };
    let rows_per_chunk = height.div_ceil(n_threads);
    let out_chunk_len = rows_per_chunk * width * 4;

    std::thread::scope(|s| {
        for (chunk_idx, out_chunk) in out.chunks_mut(out_chunk_len).enumerate() {
            let y_start = chunk_idx * rows_per_chunk;
            let chunk_rows = (out_chunk.len() / 4) / width;
            let anim_ref = &anim;
            s.spawn(move || {
                for local_y in 0..chunk_rows {
                    let y = y_start + local_y;
                    let row_off = y * width;
                    let out_row = &mut out_chunk[local_y * width * 4..(local_y + 1) * width * 4];
                    let src_row = &frame_bgr[row_off * 3..(row_off + width) * 3];
                    let mask_row = &mask[row_off..row_off + width];
                    let dist_row = &dist[row_off..row_off + width];
                    for x in 0..width {
                        let m = mask_row[x];
                        let d = dist_row[x];
                        if m < 0.02 && d > max_effect_dist {
                            continue;
                        }
                        let fg_a = clamp_mask(m);
                        let eff_a = if d > max_effect_dist {
                            0.0
                        } else {
                            effect_alpha_at(d, anim_ref, params.outline_enabled)
                        };

                        if fg_a == 0.0 && eff_a == 0.0 {
                            continue;
                        }

                        let dst = &mut out_row[x * 4..x * 4 + 4];
                        let src = &src_row[x * 3..x * 3 + 3];
                        if fg_a == 1.0 {
                            dst[0] = src[2];
                            dst[1] = src[1];
                            dst[2] = src[0];
                            dst[3] = 255;
                            continue;
                        }

                        let fg_r = src[2] as f32;
                        let fg_g = src[1] as f32;
                        let fg_b = src[0] as f32;

                        let eff_contrib = eff_a * (1.0 - fg_a);
                        let out_a = (fg_a + eff_contrib).clamp(0.0, 1.0);

                        let eff_rgb = if eff_contrib > 0.0 {
                            sample_effect_rgb(x, y, inv_w, inv_h, anim_ref, lut)
                        } else {
                            [0.0, 0.0, 0.0]
                        };

                        let premul_r = fg_r * fg_a + eff_rgb[0] * eff_contrib;
                        let premul_g = fg_g * fg_a + eff_rgb[1] * eff_contrib;
                        let premul_b = fg_b * fg_a + eff_rgb[2] * eff_contrib;

                        let a_u8 = (out_a * 255.0).round().clamp(0.0, 255.0) as u8;
                        if a_u8 == 0 {
                            continue;
                        }

                        if params.premultiplied_alpha {
                            dst[0] = (premul_r.round().clamp(0.0, a_u8 as f32)) as u8;
                            dst[1] = (premul_g.round().clamp(0.0, a_u8 as f32)) as u8;
                            dst[2] = (premul_b.round().clamp(0.0, a_u8 as f32)) as u8;
                        } else {
                            let inv_a = 1.0 / out_a;
                            dst[0] = (premul_r * inv_a).round().clamp(0.0, 255.0) as u8;
                            dst[1] = (premul_g * inv_a).round().clamp(0.0, 255.0) as u8;
                            dst[2] = (premul_b * inv_a).round().clamp(0.0, 255.0) as u8;
                        }
                        dst[3] = a_u8;
                    }
                }
            });
        }
    });

    out
}

/// Compone la silueta + contorno animado sobre un fondo Chroma Key BGR sólido.
pub fn compose_chroma_bgr_buf(
    frame_bgr: &[u8],
    mask: &[f32],
    dist: &[f32],
    width: usize,
    height: usize,
    chroma_bgr: [u8; 3],
    params: &ComposeParams,
) -> Vec<u8> {
    let total = width * height;
    debug_assert_eq!(frame_bgr.len(), total * 3);
    debug_assert_eq!(mask.len(), total);
    debug_assert_eq!(dist.len(), total);

    let mut out = vec![0u8; total * 3];
    let anim = compute_anim_state(params);
    let lut = rainbow_lut();
    let inv_w = if width > 1 {
        0.5 / ((width - 1) as f32)
    } else {
        0.0
    };
    let inv_h = if height > 1 {
        0.5 / ((height - 1) as f32)
    } else {
        0.0
    };

    let bg_b = chroma_bgr[0] as f32;
    let bg_g = chroma_bgr[1] as f32;
    let bg_r = chroma_bgr[2] as f32;

    for y in 0..height {
        let row_off = y * width;
        for x in 0..width {
            let i = row_off + x;
            let fg_a = clamp_mask(mask[i]);
            let eff_a = effect_alpha_at(dist[i], &anim, params.outline_enabled);
            let dst = &mut out[i * 3..i * 3 + 3];

            if fg_a == 0.0 && eff_a == 0.0 {
                dst.copy_from_slice(&chroma_bgr);
                continue;
            }

            if fg_a == 1.0 {
                let src = &frame_bgr[i * 3..i * 3 + 3];
                dst.copy_from_slice(src);
                continue;
            }

            let (base_r, base_g, base_b) = if eff_a > 0.0 {
                let eff_rgb = sample_effect_rgb(x, y, inv_w, inv_h, &anim, lut);
                let inv_e = 1.0 - eff_a;
                (
                    eff_rgb[0] * eff_a + bg_r * inv_e,
                    eff_rgb[1] * eff_a + bg_g * inv_e,
                    eff_rgb[2] * eff_a + bg_b * inv_e,
                )
            } else {
                (bg_r, bg_g, bg_b)
            };

            let src = &frame_bgr[i * 3..i * 3 + 3];
            let inv_f = 1.0 - fg_a;
            dst[0] = ((src[0] as f32) * fg_a + base_b * inv_f)
                .round()
                .clamp(0.0, 255.0) as u8;
            dst[1] = ((src[1] as f32) * fg_a + base_g * inv_f)
                .round()
                .clamp(0.0, 255.0) as u8;
            dst[2] = ((src[2] as f32) * fg_a + base_r * inv_f)
                .round()
                .clamp(0.0, 255.0) as u8;
        }
    }

    out
}

#[cfg(test)]
mod tests {
    use super::*;

    fn synthetic_data(w: usize, h: usize) -> (Vec<u8>, Vec<f32>, Vec<f32>) {
        let mut frame = vec![0u8; w * h * 3];
        let mut mask = vec![0.0f32; w * h];
        let mut dist = vec![50.0f32; w * h];
        for y in 0..h {
            for x in 0..w {
                let i = y * w + x;
                // Fondo rojizo BGR
                frame[i * 3] = 20;
                frame[i * 3 + 1] = 30;
                frame[i * 3 + 2] = 200;
                if (4..12).contains(&x) && (4..12).contains(&y) {
                    mask[i] = 1.0;
                    dist[i] = 0.0;
                    // Persona BGR = (180, 150, 120)
                    frame[i * 3] = 180;
                    frame[i * 3 + 1] = 150;
                    frame[i * 3 + 2] = 120;
                } else {
                    let dx = if x < 4 {
                        4 - x
                    } else if x >= 12 {
                        x - 11
                    } else {
                        0
                    };
                    let dy = if y < 4 {
                        4 - y
                    } else if y >= 12 {
                        y - 11
                    } else {
                        0
                    };
                    dist[i] = ((dx * dx + dy * dy) as f32).sqrt();
                }
            }
        }
        (frame, mask, dist)
    }

    #[test]
    fn rgba_background_is_exact_transparent_and_premul_valid() {
        let (frame, mask, dist) = synthetic_data(16, 16);
        let params = ComposeParams {
            outline_enabled: true,
            color_rgb: [0, 255, 255],
            thickness: 2.0,
            opacity: 1.0,
            glow_radius: 3.0,
            glow_intensity: 0.7,
            animation_mode: AnimationMode::Static,
            animation_speed: 1.0,
            elapsed_s: 0.0,
            premultiplied_alpha: true,
        };
        let out = compose_rgba_buf(&frame, &mask, &dist, 16, 16, &params);
        // Esquina lejana: totalmente transparente
        assert_eq!(&out[0..4], &[0, 0, 0, 0]);
        // Centro de persona: RGB intacto con alpha 255
        let c = (8 * 16 + 8) * 4;
        assert_eq!(&out[c..c + 4], &[120, 150, 180, 255]);
        // Invariante premultiplied alpha: R,G,B <= A en todos los píxeles
        for px in out.chunks_exact(4) {
            assert!(px[0] <= px[3] && px[1] <= px[3] && px[2] <= px[3]);
        }
    }

    #[test]
    fn rainbow_and_wave_and_breathing_work() {
        let (frame, mask, dist) = synthetic_data(16, 16);
        let mut params = ComposeParams {
            outline_enabled: true,
            color_rgb: [168, 85, 247],
            thickness: 2.0,
            opacity: 1.0,
            glow_radius: 0.0,
            glow_intensity: 0.0,
            animation_mode: AnimationMode::Rainbow,
            animation_speed: 1.0,
            elapsed_s: 0.0,
            premultiplied_alpha: true,
        };
        let r0 = compose_rgba_buf(&frame, &mask, &dist, 16, 16, &params);
        params.elapsed_s = 1.5;
        let r1 = compose_rgba_buf(&frame, &mask, &dist, 16, 16, &params);
        let edge = (8 * 16 + 3) * 4;
        assert_ne!(&r0[edge..edge + 4], &r1[edge..edge + 4]);

        params.animation_mode = AnimationMode::RainbowWave;
        let wave = compose_rgba_buf(&frame, &mask, &dist, 16, 16, &params);
        let top_edge = (3 * 16 + 8) * 4;
        let bottom_edge = (12 * 16 + 8) * 4;
        assert_ne!(
            &wave[top_edge..top_edge + 3],
            &wave[bottom_edge..bottom_edge + 3]
        );

        params.animation_mode = AnimationMode::Breathing;
        params.elapsed_s = 0.5;
        let b_peak = compose_rgba_buf(&frame, &mask, &dist, 16, 16, &params);
        params.elapsed_s = 1.5;
        let b_low = compose_rgba_buf(&frame, &mask, &dist, 16, 16, &params);
        assert!(b_peak[edge + 3] >= b_low[edge + 3]);
    }

    #[test]
    fn chroma_bgr_background_is_exact() {
        let (frame, mask, dist) = synthetic_data(16, 16);
        let params = ComposeParams {
            outline_enabled: false,
            color_rgb: [0, 255, 255],
            thickness: 6.0,
            opacity: 1.0,
            glow_radius: 10.0,
            glow_intensity: 0.8,
            animation_mode: AnimationMode::Static,
            animation_speed: 1.0,
            elapsed_s: 0.0,
            premultiplied_alpha: true,
        };
        let out = compose_chroma_bgr_buf(&frame, &mask, &dist, 16, 16, [0, 255, 0], &params);
        assert_eq!(&out[0..3], &[0, 255, 0]);
        let c = (8 * 16 + 8) * 3;
        assert_eq!(&out[c..c + 3], &[180, 150, 120]);
    }
}

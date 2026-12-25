mod core;

use numpy::{
    PyArray1, PyArray3, PyArrayMethods, PyReadonlyArray2, PyReadonlyArray3, PyUntypedArrayMethods,
};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

use crate::core::{compose_chroma_bgr_buf, compose_rgba_buf, AnimationMode, ComposeParams};

#[pyfunction]
fn backend_version() -> &'static str {
    env!("CARGO_PKG_VERSION")
}

#[allow(clippy::too_many_arguments)]
#[pyfunction]
fn compose_rgba<'py>(
    py: Python<'py>,
    frame_bgr: PyReadonlyArray3<'py, u8>,
    mask: PyReadonlyArray2<'py, f32>,
    dist: PyReadonlyArray2<'py, f32>,
    outline_enabled: bool,
    color_rgb: [u8; 3],
    thickness: f32,
    opacity: f32,
    glow_radius: f32,
    glow_intensity: f32,
    animation_mode: &str,
    animation_speed: f32,
    elapsed_s: f32,
    premultiplied_alpha: bool,
) -> PyResult<Bound<'py, PyArray3<u8>>> {
    let f_shape = frame_bgr.shape();
    let m_shape = mask.shape();
    let d_shape = dist.shape();
    if f_shape[2] != 3 {
        return Err(PyValueError::new_err("frame_bgr debe tener 3 canales."));
    }
    let height = f_shape[0];
    let width = f_shape[1];
    if m_shape != [height, width] || d_shape != [height, width] {
        return Err(PyValueError::new_err(
            "mask y dist deben coincidir con (height, width) de frame_bgr.",
        ));
    }

    let mode = AnimationMode::parse(animation_mode).map_err(PyValueError::new_err)?;
    let f_slice = frame_bgr.as_slice()?;
    let m_slice = mask.as_slice()?;
    let d_slice = dist.as_slice()?;

    let params = ComposeParams {
        outline_enabled,
        color_rgb,
        thickness,
        opacity,
        glow_radius,
        glow_intensity,
        animation_mode: mode,
        animation_speed,
        elapsed_s,
        premultiplied_alpha,
    };

    let data =
        py.allow_threads(|| compose_rgba_buf(f_slice, m_slice, d_slice, width, height, &params));
    PyArray1::from_vec(py, data)
        .reshape([height, width, 4])
        .map_err(|e| PyValueError::new_err(format!("Error al dar forma RGBA: {e}")))
}

#[allow(clippy::too_many_arguments)]
#[pyfunction]
fn compose_chroma_bgr<'py>(
    py: Python<'py>,
    frame_bgr: PyReadonlyArray3<'py, u8>,
    mask: PyReadonlyArray2<'py, f32>,
    dist: PyReadonlyArray2<'py, f32>,
    chroma_bgr: [u8; 3],
    outline_enabled: bool,
    color_rgb: [u8; 3],
    thickness: f32,
    opacity: f32,
    glow_radius: f32,
    glow_intensity: f32,
    animation_mode: &str,
    animation_speed: f32,
    elapsed_s: f32,
) -> PyResult<Bound<'py, PyArray3<u8>>> {
    let f_shape = frame_bgr.shape();
    let m_shape = mask.shape();
    let d_shape = dist.shape();
    if f_shape[2] != 3 {
        return Err(PyValueError::new_err("frame_bgr debe tener 3 canales."));
    }
    let height = f_shape[0];
    let width = f_shape[1];
    if m_shape != [height, width] || d_shape != [height, width] {
        return Err(PyValueError::new_err(
            "mask y dist deben coincidir con (height, width) de frame_bgr.",
        ));
    }

    let mode = AnimationMode::parse(animation_mode).map_err(PyValueError::new_err)?;
    let f_slice = frame_bgr.as_slice()?;
    let m_slice = mask.as_slice()?;
    let d_slice = dist.as_slice()?;

    let params = ComposeParams {
        outline_enabled,
        color_rgb,
        thickness,
        opacity,
        glow_radius,
        glow_intensity,
        animation_mode: mode,
        animation_speed,
        elapsed_s,
        premultiplied_alpha: true,
    };

    let data = py.allow_threads(|| {
        compose_chroma_bgr_buf(
            f_slice, m_slice, d_slice, width, height, chroma_bgr, &params,
        )
    });
    PyArray1::from_vec(py, data)
        .reshape([height, width, 3])
        .map_err(|e| PyValueError::new_err(format!("Error al dar forma BGR: {e}")))
}

#[pymodule]
fn _native(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(backend_version, m)?)?;
    m.add_function(wrap_pyfunction!(compose_rgba, m)?)?;
    m.add_function(wrap_pyfunction!(compose_chroma_bgr, m)?)?;
    Ok(())
}

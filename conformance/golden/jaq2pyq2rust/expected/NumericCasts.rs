//! ```cargo
//! [package]
//! edition = "2021"
//! [dependencies]
//!
//! ```

#![allow(clippy::assertions_on_constants)]
#![allow(clippy::bool_comparison)]
#![allow(clippy::collapsible_else_if)]
#![allow(clippy::comparison_to_empty)]
#![allow(clippy::double_parens)] // https://github.com/adsharma/py2many/issues/17
#![allow(clippy::eq_op)]
#![allow(clippy::let_with_type_underscore)]
#![allow(clippy::map_identity)]
#![allow(clippy::needless_return)]
#![allow(clippy::nonminimal_bool)]
#![allow(clippy::partialeq_to_none)]
#![allow(clippy::print_literal)]
#![allow(clippy::ptr_arg)]
#![allow(clippy::redundant_static_lifetimes)] // https://github.com/adsharma/py2many/issues/266
#![allow(clippy::unnecessary_cast)]
#![allow(clippy::upper_case_acronyms)]
#![allow(clippy::useless_vec)]
#![allow(non_camel_case_types)]
#![allow(non_snake_case)]
#![allow(non_upper_case_globals)]
#![allow(unused_imports)]
#![allow(unused_mut)]
#![allow(unused_parens)]

pub(crate) struct NumericCasts {}

impl NumericCasts {
    pub(crate) fn longToInt(x: i64) -> i32 {
        return (x as i32);
    }

    pub(crate) fn intToByte(x: i32) -> i8 {
        return (x as i8);
    }

    pub(crate) fn intToLong(x: i32) -> i64 {
        return (x as i64);
    }

    pub(crate) fn charToInt(c: u16) -> i32 {
        return (c as i32);
    }

    pub(crate) fn intToChar(x: i32) -> u16 {
        return (x as u16);
    }

    pub(crate) fn longToDouble(x: i64) -> f64 {
        return (x as f64);
    }

    pub(crate) fn doubleToLong(x: f64) -> i64 {
        return (x as i64);
    }

    pub(crate) fn doubleToInt(x: f64) -> i32 {
        return (x as i32);
    }

    pub(crate) fn intToDouble(x: i32) -> f64 {
        return (x as f64);
    }

    pub(crate) fn longToByte(x: i64) -> i8 {
        return (x as i8);
    }
}

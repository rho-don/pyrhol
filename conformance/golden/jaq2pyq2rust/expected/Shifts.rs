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

pub(crate) struct Shifts {}

impl Shifts {
    pub fn leftShift(value: i32, count: i32) -> i32 {
        return ((value as i32) << (count & 31));
    }

    pub fn arithmeticRight(value: i32, count: i32) -> i32 {
        return ((value as i32) >> (count & 31));
    }

    pub fn unsignedRight(value: i32, count: i32) -> i32 {
        return (((value as u32) >> ((count & 31) as u32)) as i32);
    }

    pub fn chained(value: i32, count: i32) -> i32 {
        return (((((value as i32) >> (count & 31)) as u32) >> ((1 & 31) as u32)) as i32);
    }

    pub fn narrowByte(value: i8, count: i32) -> i32 {
        return ((value as i32) << (count & 31));
    }

    pub fn narrowChar(value: u16, count: i32) -> i32 {
        return ((value as i32) >> (count & 31));
    }

    pub fn longShift(value: i64, count: i32) -> i64 {
        return (((value as u64) >> ((count & 63) as u64)) as i64);
    }

    pub fn longArrayShift(values: &Vec<i64>, count: i32) -> i64 {
        return (((values[0 as usize] as u64) >> ((count & 63) as u64)) as i64);
    }

    pub fn compound(value: i32, count: i32) -> i32 {
        let mut result: i32 = value;
        result = ((result as i32) << (count & 31));
        result = ((result as i32) >> (count & 31));
        result = (((result as u32) >> ((count & 31) as u32)) as i32);
        return result;
    }

    pub fn compoundByte(value: i8, count: i32) -> i8 {
        let mut result: i8 = value;
        result = ((((result as u32) >> ((count & 31) as u32)) as i32) as i8);
        return result;
    }
}

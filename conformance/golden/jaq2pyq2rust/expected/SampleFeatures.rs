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

pub(crate) const LIMIT: i32 = 3;
pub(crate) struct SampleFeatures {}

impl SampleFeatures {
    pub(crate) fn total(values: &Vec<i32>) -> i32 {
        let mut sum: i32 = 0;
        let i: i32 = 0;
        let mut k: i32 = 0;
        while k < (values.len() as i32 as i32) {
            sum = (sum | values[k as usize]);
            k += 1;
        }
        for value in values {
            sum = (sum | *value);
        }
        let size = values.len() as i32;
        let magnitude = if -(sum) >= 0 { -(sum) } else { -(-(sum)) };
        return if (size as i32) > LIMIT {
            magnitude
        } else {
            size
        };
    }
}

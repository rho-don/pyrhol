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

pub(crate) struct LoopBreak {}

impl LoopBreak {
    pub fn firstIndex(values: &Vec<i32>, target: i32) -> i32 {
        let mut found: i32 = -1;
        let mut i: i32 = 0;
        while i < (values.len() as i32 as i32) {
            if values[i as usize] == target {
                found = i;
                break;
            }
            i += 1;
        }
        return found;
    }

    pub fn countUntil(limit: i32, stop: i32) -> i32 {
        let mut count: i32 = 0;
        while count < limit {
            if count == stop {
                break;
            }
            count += 1;
        }
        return count;
    }

    pub fn firstNegative(values: &Vec<i32>) -> i32 {
        let mut found: i32 = 0;
        for value in values {
            if *value < 0 {
                found = *value;
                break;
            }
        }
        return found;
    }
}

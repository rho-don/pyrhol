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

pub(crate) struct ControlFlow {}

impl ControlFlow {
    pub fn absValue(&self, x: i32) -> i32 {
        if x < 0 {
            return -(x);
        } else {
            return x;
        }
    }

    pub fn maxValue(&self, a: i32, b: i32) -> i32 {
        if a > b {
            return a;
        }
        return b;
    }

    pub fn sumTo(&self, n: i32) -> i32 {
        let mut i: i32 = 0;
        let mut sum: i32 = 0;
        while i < n {
            sum = (sum + i);
            i = (i + 1);
        }
        return sum;
    }

    pub fn inRange(&self, x: i32) -> bool {
        return x >= 0 && x < 10;
    }

    pub fn logIfNegative(&self, x: i32) {
        if x >= 0 {
            return;
        }
        println!("{}", x);
    }
}

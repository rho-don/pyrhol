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

#[derive(Clone, Debug, Eq, Hash, PartialEq)]
pub(crate) enum Color {
    RED = 0,
    GREEN = 1,
    BLUE = 2,
}

impl Color {
    pub(crate) fn name(&self) -> &'static str {
        match self {
            Color::RED => "RED",
            Color::GREEN => "GREEN",
            Color::BLUE => "BLUE",
        }
    }
}

pub(crate) struct EnumSwitch {}

impl EnumSwitch {
    pub(crate) fn colorCode(color: Color) -> i32 {
        if color == Color::RED {
            return 1;
        } else {
            if color == Color::GREEN || color == Color::BLUE {
                return 2;
            } else {
                return 0;
            }
        }
    }

    pub(crate) fn sizeRank(size: i32) -> i32 {
        let mut rank: i32 = 0;
        if size == 0 {
            rank = 10;
        } else {
            if size == 1 || size == 2 {
                rank = 20;
            } else {
                rank = 30;
            }
        }
        return rank;
    }
}

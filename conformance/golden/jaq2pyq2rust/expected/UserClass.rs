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

pub(crate) struct Counter {
    pub(crate) value: i32,
}

impl Counter {
    pub fn __init__(&mut self, value: i32) {
        self.value = value;
    }

    pub(crate) fn get(&self) -> i32 {
        return self.value;
    }

    pub(crate) fn increment(&mut self) -> i32 {
        self.value = ((self.value as i32) + 1);
        return self.value;
    }
}

pub(crate) struct UserClasses {}

impl UserClasses {
    pub(crate) fn run(start: i32) -> i32 {
        let counter: Counter = Counter { value: start };
        return (counter.increment() + counter.get());
    }
}

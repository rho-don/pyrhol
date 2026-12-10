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

pub(crate) trait Counter {
    fn count(&self) -> i32;
    fn matches(&self, value: i32) -> bool;
}

pub(crate) struct StepCounter {
    pub(crate) step: i32,
}

impl StepCounter {
    pub fn __init__(&mut self, step: i32) {
        self.step = step;
    }

    pub fn count(&self) -> i32 {
        return self.step;
    }

    pub fn matches(&self, value: i32) -> bool {
        return value == (self.step as i32);
    }
}
impl Counter for StepCounter {
    fn count(&self) -> i32 {
        return self.count();
    }
    fn matches(&self, value: i32) -> bool {
        return self.matches(value);
    }
}

pub(crate) struct InterfaceUse {}

impl InterfaceUse {
    pub(crate) fn run(step: i32) -> bool {
        let counter: StepCounter = StepCounter { step: step };
        return counter.matches(counter.count());
    }
}

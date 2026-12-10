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

pub(crate) struct CastObject {}

impl CastObject {
    pub(crate) fn firstInt(values: &Vec<std::rc::Rc<dyn std::any::Any>>) -> i32 {
        let inner: Vec<i32> = (values[0 as usize].clone())
            .downcast_ref::<Vec<i32>>()
            .expect("invalid JAQ cast to Vec<i32>")
            .clone();
        return inner[0 as usize];
    }

    pub(crate) fn firstString(values: &Vec<std::rc::Rc<dyn std::any::Any>>) -> &str {
        return Box::leak(
            ((values[1 as usize].clone())
                .downcast_ref::<String>()
                .expect("invalid JAQ cast to String")
                .clone())
            .into_boxed_str(),
        );
    }
}

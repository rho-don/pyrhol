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

pub struct ObjectArrays {}

impl ObjectArrays {
    pub fn count(&self, values: &Vec<std::rc::Rc<dyn std::any::Any>>) -> i32 {
        return values.len() as i32;
    }

    pub fn countFrozen(&self, values: &[std::rc::Rc<dyn std::any::Any>]) -> i32 {
        return values.len() as i32;
    }

    pub fn literalLength(&self) -> i32 {
        let values: Vec<std::rc::Rc<dyn std::any::Any>> = vec![
            std::rc::Rc::new(1) as std::rc::Rc<dyn std::any::Any>,
            std::rc::Rc::new("a".to_string()) as std::rc::Rc<dyn std::any::Any>,
        ];
        return values.len() as i32;
    }

    pub fn frozenLiteralLength(&self) -> i32 {
        let values: &[std::rc::Rc<dyn std::any::Any>] = &[
            std::rc::Rc::new(1) as std::rc::Rc<dyn std::any::Any>,
            std::rc::Rc::new("a".to_string()) as std::rc::Rc<dyn std::any::Any>,
        ];
        return values.len() as i32;
    }

    pub fn first(
        &self,
        values: &Vec<std::rc::Rc<dyn std::any::Any>>,
    ) -> std::rc::Rc<dyn std::any::Any> {
        return values[0 as usize].clone();
    }

    pub fn firstFrozen(
        &self,
        values: &[std::rc::Rc<dyn std::any::Any>],
    ) -> std::rc::Rc<dyn std::any::Any> {
        return values[0].clone();
    }

    pub fn make(&self, n: i32) -> Vec<std::rc::Rc<dyn std::any::Any>> {
        let values: Vec<std::rc::Rc<dyn std::any::Any>> = (0..n)
            .map(|_| std::rc::Rc::new(0) as std::rc::Rc<dyn std::any::Any>)
            .collect::<Vec<std::rc::Rc<dyn std::any::Any>>>();
        return values;
    }

    pub fn frozenDynamicLength(&self, n: i32) -> i32 {
        let values: &[std::rc::Rc<dyn std::any::Any>] = &(0..n)
            .map(|_| std::rc::Rc::new(0) as std::rc::Rc<dyn std::any::Any>)
            .collect::<Vec<std::rc::Rc<dyn std::any::Any>>>();
        return values.len() as i32;
    }

    pub fn firstInLoop(
        &self,
        values: &[std::rc::Rc<dyn std::any::Any>],
    ) -> std::rc::Rc<dyn std::any::Any> {
        for value in values.iter().cloned() {
            return value;
        }
        return values[0].clone();
    }
}
pub fn wrap(text: &str, nums: &Vec<i32>) -> Vec<std::rc::Rc<dyn std::any::Any>> {
    let values: Vec<std::rc::Rc<dyn std::any::Any>> = vec![
        std::rc::Rc::new(text.to_string()) as std::rc::Rc<dyn std::any::Any>,
        std::rc::Rc::new(nums.to_vec()) as std::rc::Rc<dyn std::any::Any>,
    ];
    return values;
}

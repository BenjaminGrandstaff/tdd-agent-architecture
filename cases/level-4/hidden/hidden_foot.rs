//! Hidden acceptance tests for level 4. Never shown to the pipeline.
use occt_parametric_core::document::CURRENT_SCHEMA_VERSION;
use occt_parametric_core::quantity::{LengthUnit, Quantity};

#[test]
fn a_foot_is_304_8_millimeters() {
    assert_eq!(LengthUnit::Foot.millimeter_factor(), 304.8);
    let mm = Quantity::length(2.5, LengthUnit::Foot).normalized().unwrap();
    assert!((mm - 762.0).abs() < 1e-9, "{mm}");
}

#[test]
fn foot_is_written_foot_in_documents() {
    assert_eq!(serde_json::to_string(&LengthUnit::Foot).unwrap(), "\"foot\"");
    let unit: LengthUnit = serde_json::from_str("\"foot\"").unwrap();
    assert_eq!(unit, LengthUnit::Foot);
}

#[test]
fn other_units_are_unchanged() {
    assert_eq!(LengthUnit::Inch.millimeter_factor(), 25.4);
    assert_eq!(serde_json::to_string(&LengthUnit::Inch).unwrap(), "\"inch\"");
}

#[test]
fn drawings_label_feet_ft() {
    for source in [include_str!("../src/drawing/dimensions.rs"), include_str!("../src/drawing/gdt.rs")] {
        let compact: String = source.split_whitespace().collect();
        assert!(compact.contains("LengthUnit::Foot=>\"ft\""), "a drawing label for feet is missing");
    }
}

#[test]
fn schema_version_is_the_next_one() {
    assert_eq!(CURRENT_SCHEMA_VERSION, 187);
}

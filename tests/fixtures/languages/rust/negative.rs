fn safe() -> &'static str {
    // unsafe { invoke(); } extern "C" {}
    "SYNTHETIC_LITERAL_MUST_STAY_PRIVATE unsafe { value }"
}

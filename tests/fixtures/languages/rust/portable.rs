fn decide(a: bool, b: bool, values: &[i32]) -> i32 {
    if a && b {
        for item in values {
            if *item != 0 {
                return *item;
            }
        }
    }
    return 0;
}

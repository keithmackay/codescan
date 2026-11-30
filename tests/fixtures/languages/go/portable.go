package sample
func decide(a bool, b bool, values []int) int {
    if a && b {
        for _, item := range values {
            if item != 0 {
                return item
            }
        }
    }
    return 0
}

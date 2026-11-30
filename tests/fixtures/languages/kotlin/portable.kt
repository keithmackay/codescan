fun decide(a: Boolean, b: Boolean, values: List<Boolean>): Boolean {
    if (a && b) {
        for (item in values) {
            if (item) {
                return item
            }
        }
    }
    return false
}

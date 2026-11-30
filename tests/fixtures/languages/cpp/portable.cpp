int decide(int a, int b, int *items, int count) {
    if (a && b) {
        for (int i = 0; i < count; ++i) {
            if (items[i]) {
                return items[i];
            }
        }
    }
    return 0;
}

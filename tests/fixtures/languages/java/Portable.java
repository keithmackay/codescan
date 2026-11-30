class Portable {
    Object choose(boolean a, boolean b, Object[] values) {
        if (a && b) {
            for (Object item : values) {
                if (item != null) {
                    return item;
                }
            }
        }
        return null;
    }
}

class Portable {
    object Choose(bool a, bool b, object[] values) {
        if (a && b) {
            foreach (object item in values) {
                if (item != null) {
                    return item;
                }
            }
        }
        return null;
    }
}

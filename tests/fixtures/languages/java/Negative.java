class Negative {
    void process(Object input) throws Exception {
        String example = "Runtime.getRuntime().exec(input); MessageDigest.getInstance()";
        // new ObjectInputStream(input);
        MessageDigest.getInstance("SHA-256");
        Other.MessageDigest.getInstance("MD5");
        Other.Runtime.getRuntime().exec(input);
        new Other.ObjectInputStream(input);
    }
}

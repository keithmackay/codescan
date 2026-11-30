fun safe() {
    val text = "SYNTHETIC_LITERAL_MUST_STAY_PRIVATE MessageDigest.getInstance"
    // MessageDigest.getInstance("MD5")
    java.security.MessageDigest.getInstance("SHA-256")
}

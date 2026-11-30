int safe() {
    const char *text = "SYNTHETIC_LITERAL_MUST_STAY_PRIVATE gets(dst) strcpy(dst, src) system(value)";
    // if (a && b) system(value);
    std::system(nullptr);
    return 0;
}

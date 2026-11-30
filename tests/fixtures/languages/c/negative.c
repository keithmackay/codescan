int safe(void) {
    const char *text = "SYNTHETIC_LITERAL_MUST_STAY_PRIVATE gets(dst) strcpy(dst, src) system(value)";
    /* if (a && b) system(value); */
    system(0);
    return 0;
}

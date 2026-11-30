void inspect(char *dst, const char *src) {
    gets(dst);
    strcpy(dst, src);
    system("echo synthetic");
}

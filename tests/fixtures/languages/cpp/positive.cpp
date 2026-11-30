void inspect(char *dst, const char *src) {
    ::gets(dst);
    std::strcpy(dst, src);
    std::system("echo synthetic");
}

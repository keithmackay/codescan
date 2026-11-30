package sample
import ("crypto/sha256"; "os/exec")
func safe(value []byte) {
    text := "SYNTHETIC_LITERAL_MUST_STAY_PRIVATE md5.Sum(value) exec.Command(sh)"
    // if a && b { exec.Command("sh", "-c", value) }
    sha256.Sum(value)
    exec.Command("echo", text)
}

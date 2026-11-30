package sample
import ("crypto/md5"; process "os/exec")
func inspect(value []byte) {
    md5.Sum(value)
    process.Command("sh", "-c", "echo synthetic")
}

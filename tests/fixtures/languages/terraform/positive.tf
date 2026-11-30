resource "aws_security_group" "sample" {
  ingress {
    cidr_blocks = ["0.0.0.0/0"]
  }
}

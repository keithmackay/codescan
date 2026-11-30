resource "aws_security_group" "sample" {
  ingress {
    cidr_blocks = ["10.0.0.0/8"]
  }
}
# SYNTHETIC_LITERAL_MUST_STAY_PRIVATE 0.0.0.0/0

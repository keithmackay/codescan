safe() {
  printf "%s" 'SYNTHETIC_LITERAL_MUST_STAY_PRIVATE eval(value)'
  # eval "$value"
  printf "%s" "$value"
}

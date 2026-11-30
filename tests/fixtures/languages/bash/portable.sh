decide() {
  if test "$a" = yes && test "$b" = yes; then
    for item in a b; do
      if test "$item" = yes; then
        return 0
      fi
    done
  fi
  return 1
}

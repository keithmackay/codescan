def decide(a: Boolean, b: Boolean, values: List[Boolean]): Boolean = {
  if (a && b) {
    for (item <- values) {
      if (item) {
        return item
      }
    }
  }
  false
}

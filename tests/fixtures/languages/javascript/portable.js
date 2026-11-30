function decide(a, b, items) {
  if (a && b) {
    for (const item of items) {
      if (item) {
        return item;
      }
    }
  }
  return null;
}

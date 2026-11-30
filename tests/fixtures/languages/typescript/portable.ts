function decide(a: boolean, b: boolean, items: number[]) {
  if (a && b) {
    for (const item of items) {
      if (item) {
        return item;
      }
    }
  }
  return null;
}

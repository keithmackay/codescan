def decide(a, b, values)
  if a && b
    for item in values
      if item
        return item
      end
    end
  end
  nil
end

def safe(value)
  text = "SYNTHETIC_LITERAL_MUST_STAY_PRIVATE eval(value)"
  # eval(value)
  obj.eval(value)
  text
end

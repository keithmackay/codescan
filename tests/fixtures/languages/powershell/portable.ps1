function Decide {
    param($a, $b, $values)
    if ($a -and $b) {
        foreach ($item in $values) {
            if ($item) {
                return $item
            }
        }
    }
    return $false
}

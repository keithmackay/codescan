function Safe {
    Write-Output 'SYNTHETIC_LITERAL_MUST_STAY_PRIVATE Invoke-Expression $value'
    # iex $value
    Write-Output $value
}

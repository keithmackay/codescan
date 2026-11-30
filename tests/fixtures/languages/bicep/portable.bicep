resource one 'Microsoft.Storage/storageAccounts@2023-01-01' = { name: 'one' }
resource two 'Microsoft.Storage/storageAccounts@2023-01-01' = { name: 'two' }
module helper './helper.bicep' = { name: 'helper' }

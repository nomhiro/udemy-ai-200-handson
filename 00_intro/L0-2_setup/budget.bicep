// L0-2: サブスクリプションに予算とアラートを置く
// 予算は「知らせる」しくみです。リソースは止まらず、課金も続きます。
targetScope = 'subscription'

@description('予算の名前')
param budgetName string = 'budget-ai200-handson'

@description('1か月の予算の金額（サブスクリプションの請求の通貨）')
param amount int

@description('予算の開始日。月の1日（YYYY-MM-DD）。既定は今月の1日')
param startDate string = utcNow('yyyy-MM-01')

@description('アラートを受け取るメールアドレス')
param contactEmail string

resource budget 'Microsoft.Consumption/budgets@2023-11-01' = {
  name: budgetName
  properties: {
    category: 'Cost'
    amount: amount
    timeGrain: 'Monthly'
    timePeriod: {
      startDate: startDate
    }
    notifications: {
      actual80: {
        enabled: true
        operator: 'GreaterThan'
        threshold: 80
        thresholdType: 'Actual'
        contactEmails: [
          contactEmail
        ]
        locale: 'ja-jp'
      }
      forecast100: {
        enabled: true
        operator: 'GreaterThan'
        threshold: 100
        thresholdType: 'Forecasted'
        contactEmails: [
          contactEmail
        ]
        locale: 'ja-jp'
      }
    }
  }
}

output budgetName string = budget.name
output amount int = budget.properties.amount

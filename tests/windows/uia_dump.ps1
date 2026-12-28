# 표준 입력으로 창 번호(HWND)를 받을 때마다 그 창의 화면 요소를 JSON 한 줄로 돌려준다. 읽기만 한다.
[Console]::InputEncoding = [Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$AE = [System.Windows.Automation.AutomationElement]
$VP = [System.Windows.Automation.ValuePattern]
$RP = [System.Windows.Automation.RangeValuePattern]
$TP = [System.Windows.Automation.TogglePattern]
$SP = [System.Windows.Automation.SelectionItemPattern]
$XP = [System.Windows.Automation.TextPattern]
[Console]::Out.WriteLine('ready')
while ($null -ne ($line = [Console]::In.ReadLine())) {
  $out = @()
  try {
    $cache = [System.Windows.Automation.CacheRequest]::new()
    foreach ($p in $AE::NameProperty, $AE::ControlTypeProperty, $AE::BoundingRectangleProperty, $AE::IsEnabledProperty,
      $AE::IsOffscreenProperty, $VP::ValueProperty, $RP::ValueProperty, $TP::ToggleStateProperty, $SP::IsSelectedProperty) { $cache.Add($p) }
    $scope = $cache.Activate()
    try {
      $root = $AE::FromHandle([IntPtr][int64]$line)
      $all = $root.FindAll([System.Windows.Automation.TreeScope]::Subtree, [System.Windows.Automation.Condition]::TrueCondition)
    } finally { $scope.Dispose() }
    foreach ($e in $all) {
      $r = $e.Cached.BoundingRectangle
      if ($r.IsEmpty) { continue }
      $type = $e.Cached.ControlType.ProgrammaticName -replace '^ControlType\.', ''
      $value = [string]$e.GetCachedPropertyValue($VP::ValueProperty)
      if ($type -in 'Document', 'Edit' -and -not $value) {
        try { $value = $e.GetCurrentPattern($XP::Pattern).DocumentRange.GetText(20000) } catch { }
      }
      $out += [ordered]@{
        name = $e.Cached.Name; type = $type; value = $value
        range = [string]$e.GetCachedPropertyValue($RP::ValueProperty)
        toggle = [string]$e.GetCachedPropertyValue($TP::ToggleStateProperty)
        selected = [bool]$e.GetCachedPropertyValue($SP::IsSelectedProperty)
        enabled = $e.Cached.IsEnabled; offscreen = $e.Cached.IsOffscreen
        rect = @([int]$r.Left, [int]$r.Top, [int]$r.Right, [int]$r.Bottom)
      }
    }
  } catch { $out = @([ordered]@{ name = "UIA error: $($_.Exception.Message)"; type = 'Error'; rect = @(0, 0, 0, 0) }) }
  [Console]::Out.WriteLine((ConvertTo-Json -InputObject @($out) -Compress -Depth 4))
}

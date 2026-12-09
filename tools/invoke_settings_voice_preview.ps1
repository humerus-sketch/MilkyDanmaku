# Windows PowerShell 5.1, using the Windows UI Automation assemblies supplied by .NET.
param([Parameter(Mandatory)][int] $ClientPid)

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes

function Wait-Element($parent, $scope, $condition, $description) {
    $deadline = [DateTime]::UtcNow.AddSeconds(30)
    do {
        $element = $parent.FindFirst($scope, $condition)
        if ($null -ne $element) { return $element }
        Start-Sleep -Milliseconds 200
    } while ([DateTime]::UtcNow -lt $deadline)
    throw "Could not find $description in client PID $ClientPid"
}

$root = [Windows.Automation.AutomationElement]::RootElement
$children = [Windows.Automation.TreeScope]::Children
$descendants = [Windows.Automation.TreeScope]::Descendants
$elementType = [Windows.Automation.AutomationElement]
$owner = [Windows.Automation.PropertyCondition]::new($elementType::ProcessIdProperty, $ClientPid)
$name = [Windows.Automation.PropertyCondition]::new($elementType::NameProperty, 'Milky弹幕姬 · 设置')
$dialog = Wait-Element $root $children ([Windows.Automation.AndCondition]::new($owner, $name)) 'settings window'

# The unbound client opens Settings on the Language page. The search field is the
# only visible edit on that page. Searching a Window field selects its page;
# clearing the filter restores the other rows, including the actual preview button.
$editType = [Windows.Automation.PropertyCondition]::new($elementType::ControlTypeProperty, [Windows.Automation.ControlType]::Edit)
$visible = [Windows.Automation.PropertyCondition]::new($elementType::IsOffscreenProperty, $false)
$search = Wait-Element $dialog $descendants ([Windows.Automation.AndCondition]::new($editType, $visible)) 'settings search field'
$value = $search.GetCurrentPattern([Windows.Automation.ValuePattern]::Pattern)
$value.SetValue('窗口不透明度')
$value.SetValue('')

$buttonType = [Windows.Automation.PropertyCondition]::new($elementType::ControlTypeProperty, [Windows.Automation.ControlType]::Button)
$previewName = [Windows.Automation.PropertyCondition]::new($elementType::NameProperty, '试听日语播报')
$preview = Wait-Element $dialog $descendants ([Windows.Automation.AndCondition]::new($buttonType, $previewName)) 'Japanese speech preview button'
$preview.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()

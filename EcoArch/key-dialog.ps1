$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
[System.Windows.Forms.Application]::EnableVisualStyles()

$hintText = $env:ECOARCH_KEY_HINT
$hasHint = -not [string]::IsNullOrWhiteSpace($hintText)
$buttonTop = if ($hasHint) { 142 } else { 102 }

$dialog = [System.Windows.Forms.Form]::new()
$dialog.Text = 'EcoArch Assistant'
$dialog.ClientSize = [System.Drawing.Size]::new(455, $buttonTop + 52)
$dialog.StartPosition = 'CenterScreen'
$dialog.FormBorderStyle = 'FixedDialog'
$dialog.MaximizeBox = $false
$dialog.MinimizeBox = $false
$dialog.TopMost = $true
$dialog.AutoScaleMode = 'Font'

$label = [System.Windows.Forms.Label]::new()
$label.Text = 'Ключ OpenRouter'
$label.SetBounds(16, 16, 423, 20)

$keyBox = [System.Windows.Forms.TextBox]::new()
$keyBox.UseSystemPasswordChar = $true
$keyBox.ShortcutsEnabled = $true
$keyBox.SetBounds(16, 40, 317, 24)

$paste = [System.Windows.Forms.Button]::new()
$paste.Text = 'Вставить'
$paste.SetBounds(341, 38, 98, 27)

$helpLabel = [System.Windows.Forms.Label]::new()
$helpLabel.Text = 'Скопируйте ключ OpenRouter и нажмите «Вставить».'
$helpLabel.SetBounds(16, 70, 423, 24)

if ($hasHint) {
    $hintLabel = [System.Windows.Forms.Label]::new()
    $hintLabel.UseMnemonic = $false
    $hintLabel.Text = $hintText
    $hintLabel.ForeColor = [System.Drawing.Color]::Firebrick
    $hintLabel.SetBounds(16, 94, 423, 40)
    $dialog.Controls.Add($hintLabel)
}

$connect = [System.Windows.Forms.Button]::new()
$connect.Text = 'Подключить'
$connect.DialogResult = 'OK'
$connect.Enabled = $false
$connect.SetBounds(170, $buttonTop, 105, 32)

$skip = [System.Windows.Forms.Button]::new()
$skip.Text = 'Без ИИ'
$skip.DialogResult = 'Ignore'
$skip.SetBounds(283, $buttonTop, 75, 32)

$cancel = [System.Windows.Forms.Button]::new()
$cancel.Text = 'Отмена'
$cancel.DialogResult = 'Cancel'
$cancel.SetBounds(366, $buttonTop, 73, 32)

$dialog.Controls.AddRange(@($label, $keyBox, $paste, $helpLabel, $connect, $skip, $cancel))
$dialog.AcceptButton = $connect
$dialog.CancelButton = $cancel
$keyBox.Add_TextChanged({ $connect.Enabled = -not [string]::IsNullOrWhiteSpace($keyBox.Text) })
$paste.Add_Click({
    try {
        $copied = [System.Windows.Forms.Clipboard]::GetText()
        if ([string]::IsNullOrWhiteSpace($copied)) {
            $helpLabel.Text = 'Буфер обмена пуст. Скопируйте ключ и нажмите «Вставить».'
            return
        }
        $keyBox.Text = $copied.Trim()
        [void]$keyBox.Focus()
        $keyBox.SelectionStart = $keyBox.TextLength
        $helpLabel.Text = 'Ключ вставлен. Нажмите «Подключить».'
    } catch {
        $helpLabel.Text = 'Не удалось прочитать буфер. Попробуйте Ctrl+V в поле.'
    }
})
$dialog.Add_Shown({ [void]$keyBox.Focus() })

try {
    switch ($dialog.ShowDialog()) {
        'OK' {
            [Console]::Write($keyBox.Text)
            exit 0
        }
        'Ignore' { exit 2 }
        default { exit 3 }
    }
} finally {
    $keyBox.Clear()
    $dialog.Dispose()
}

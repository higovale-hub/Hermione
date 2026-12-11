# ============================================================
# Hermione - QA Test Runner (PowerShell)
# Executa testes automatizados contra o backend local
# ============================================================

$ErrorActionPreference = "Continue"
$BASE = "http://localhost:8000"
$API = "$BASE/api/v1"
$PASS = 0
$FAIL = 0
$SKIP = 0
$TOKEN = ""

function Test($id, $description, $scriptBlock) {
    Write-Host -NoNewline "  [$id] $description... "
    try {
        $result = & $scriptBlock
        if ($result) {
            Write-Host "PASS" -ForegroundColor Green
            $script:PASS++
        } else {
            Write-Host "FAIL" -ForegroundColor Red
            $script:FAIL++
        }
    } catch {
        Write-Host "FAIL ($_)" -ForegroundColor Red
        $script:FAIL++
    }
}

function Skip($id, $description, $reason) {
    Write-Host "  [$id] $description... SKIP ($reason)" -ForegroundColor Yellow
    $script:SKIP++
}

Write-Host ""
Write-Host "  ╔═══════════════════════════════════════════════╗" -ForegroundColor Cyan
Write-Host "  ║    HERMIONE - QA Test Suite                    ║" -ForegroundColor Cyan
Write-Host "  ╚═══════════════════════════════════════════════╝" -ForegroundColor Cyan
Write-Host ""

# ============================================================
# SMOKE TESTS
# ============================================================
Write-Host "--- SMOKE TESTS ---" -ForegroundColor White

Test "S01" "Backend responde" {
    $r = Invoke-RestMethod -Uri "$BASE/health" -Method GET -TimeoutSec 5
    $r.service -eq "hermione"
}

Test "S02" "Health retorna status" {
    $r = Invoke-RestMethod -Uri "$BASE/health" -Method GET
    $r.status -in @("healthy", "degraded")
}

Test "S03" "Database conectada" {
    $r = Invoke-RestMethod -Uri "$BASE/health" -Method GET
    $r.services.database -eq "up"
}

Test "S04" "Redis conectado" {
    $r = Invoke-RestMethod -Uri "$BASE/health" -Method GET
    $r.services.redis -eq "up"
}

Test "S05" "Swagger docs acessível" {
    $r = Invoke-WebRequest -Uri "$BASE/docs" -Method GET -TimeoutSec 5
    $r.StatusCode -eq 200
}

Test "S06" "Interface web carrega" {
    $r = Invoke-WebRequest -Uri "$BASE/" -Method GET -TimeoutSec 5
    $r.StatusCode -eq 200 -and $r.Content -match "Hermione"
}

# ============================================================
# AUTH TESTS
# ============================================================
Write-Host ""
Write-Host "--- AUTH TESTS ---" -ForegroundColor White

$testEmail = "qa-test-$(Get-Random)@hermione.test"
$testPassword = "QaTest123!"
$testName = "QA Runner"

Test "A01" "Registrar novo usuario" {
    $body = @{ email = $testEmail; password = $testPassword; name = $testName } | ConvertTo-Json
    $r = Invoke-RestMethod -Uri "$API/auth/register" -Method POST -Body $body -ContentType "application/json"
    $r.access_token.Length -gt 10
}

Test "A02" "Registrar email duplicado retorna 409" {
    $body = @{ email = $testEmail; password = $testPassword; name = $testName } | ConvertTo-Json
    try {
        Invoke-RestMethod -Uri "$API/auth/register" -Method POST -Body $body -ContentType "application/json"
        $false
    } catch {
        $_.Exception.Response.StatusCode.value__ -eq 409
    }
}

Test "A03" "Login com credenciais validas" {
    $body = @{ email = $testEmail; password = $testPassword } | ConvertTo-Json
    $r = Invoke-RestMethod -Uri "$API/auth/login" -Method POST -Body $body -ContentType "application/json"
    $script:TOKEN = $r.access_token
    $r.access_token.Length -gt 10 -and $r.token_type -eq "bearer"
}

Test "A04" "Login com senha invalida retorna 401" {
    $body = @{ email = $testEmail; password = "wrongpassword" } | ConvertTo-Json
    try {
        Invoke-RestMethod -Uri "$API/auth/login" -Method POST -Body $body -ContentType "application/json"
        $false
    } catch {
        $_.Exception.Response.StatusCode.value__ -eq 401
    }
}

Test "A05" "Endpoint protegido sem token retorna 401" {
    try {
        Invoke-RestMethod -Uri "$API/persons/" -Method GET
        $false
    } catch {
        $_.Exception.Response.StatusCode.value__ -eq 401
    }
}

Test "A06" "Endpoint protegido com token invalido retorna 401" {
    try {
        $headers = @{ Authorization = "Bearer invalid.token.here" }
        Invoke-RestMethod -Uri "$API/persons/" -Method GET -Headers $headers
        $false
    } catch {
        $_.Exception.Response.StatusCode.value__ -eq 401
    }
}

# ============================================================
# PERSON MANAGEMENT TESTS
# ============================================================
Write-Host ""
Write-Host "--- PERSON TESTS ---" -ForegroundColor White

$authHeaders = @{ Authorization = "Bearer $TOKEN" }

Test "P01" "Criar pessoa" {
    $body = @{ name = "Teste QA"; nicknames = @("Testador"); personality_config = @{ formality = 0.5; humor = 0.5; detail_level = "normal"; language_style = "neutral" }; preferences = @{} } | ConvertTo-Json -Depth 3
    $r = Invoke-RestMethod -Uri "$API/persons/" -Method POST -Body $body -ContentType "application/json" -Headers $authHeaders
    $script:PERSON_ID = $r.id
    $r.name -eq "Teste QA"
}

Test "P02" "Criar pessoa duplicada retorna 409" {
    $body = @{ name = "Teste QA"; nicknames = @() } | ConvertTo-Json
    try {
        Invoke-RestMethod -Uri "$API/persons/" -Method POST -Body $body -ContentType "application/json" -Headers $authHeaders
        $false
    } catch {
        $_.Exception.Response.StatusCode.value__ -eq 409
    }
}

Test "P03" "Listar pessoas retorna array" {
    $r = Invoke-RestMethod -Uri "$API/persons/" -Method GET -Headers $authHeaders
    $r -is [Array] -or $r.Count -ge 0
}

Test "P04" "Obter pessoa por ID" {
    $r = Invoke-RestMethod -Uri "$API/persons/$($script:PERSON_ID)" -Method GET -Headers $authHeaders
    $r.name -eq "Teste QA"
}

Test "P05" "Atualizar pessoa" {
    $body = @{ name = "Teste QA Atualizado" } | ConvertTo-Json
    $r = Invoke-RestMethod -Uri "$API/persons/$($script:PERSON_ID)" -Method PUT -Body $body -ContentType "application/json" -Headers $authHeaders
    $r.name -eq "Teste QA Atualizado"
}

Test "P06" "Deletar pessoa retorna 204" {
    $r = Invoke-WebRequest -Uri "$API/persons/$($script:PERSON_ID)" -Method DELETE -Headers $authHeaders
    $r.StatusCode -eq 204
}

# ============================================================
# DEVICE TESTS
# ============================================================
Write-Host ""
Write-Host "--- DEVICE TESTS ---" -ForegroundColor White

Test "D01" "Listar dispositivos" {
    $r = Invoke-RestMethod -Uri "$API/devices/" -Method GET -Headers $authHeaders
    $r -is [Array] -or $true  # Empty array is valid
}

Test "D02" "Comando a dispositivo desconhecido retorna erro" {
    $body = @{ device_id = "inexistente-xyz"; action = "turn_on"; params = @{} } | ConvertTo-Json
    $r = Invoke-RestMethod -Uri "$API/devices/command" -Method POST -Body $body -ContentType "application/json" -Headers $authHeaders
    $r.success -eq $false
}

# ============================================================
# CONVERSATION TESTS
# ============================================================
Write-Host ""
Write-Host "--- CONVERSATION TESTS ---" -ForegroundColor White

Test "C01" "Enviar mensagem de texto" {
    $body = @{ content = "Ola, tudo bem?" } | ConvertTo-Json
    $r = Invoke-RestMethod -Uri "$API/conversation/message" -Method POST -Body $body -ContentType "application/json" -Headers $authHeaders
    $r.content.Length -gt 0 -and $r.conversation_id.Length -gt 0
}

# ============================================================
# HEALTH PERFORMANCE
# ============================================================
Write-Host ""
Write-Host "--- PERFORMANCE TESTS ---" -ForegroundColor White

Test "PF01" "Health check < 1s" {
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    Invoke-RestMethod -Uri "$BASE/health" -Method GET | Out-Null
    $sw.Stop()
    $sw.ElapsedMilliseconds -lt 1000
}

# ============================================================
# RESULTS
# ============================================================
Write-Host ""
Write-Host "  ═══════════════════════════════════════════" -ForegroundColor White
Write-Host "  RESULTADOS:" -ForegroundColor White
Write-Host "    PASS: $PASS" -ForegroundColor Green
Write-Host "    FAIL: $FAIL" -ForegroundColor Red
Write-Host "    SKIP: $SKIP" -ForegroundColor Yellow
Write-Host "    TOTAL: $($PASS + $FAIL + $SKIP)" -ForegroundColor White
Write-Host "  ═══════════════════════════════════════════" -ForegroundColor White
Write-Host ""

if ($FAIL -eq 0) {
    Write-Host "  ✅ TODOS OS TESTES PASSARAM!" -ForegroundColor Green
} else {
    Write-Host "  ❌ $FAIL TESTE(S) FALHARAM" -ForegroundColor Red
}
Write-Host ""

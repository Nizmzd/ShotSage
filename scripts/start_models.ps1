$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
# 可用环境变量覆盖：LLAMA_SERVER / SHOTSAGE_MODELS_DIR
$Llama = if ($env:LLAMA_SERVER) { $env:LLAMA_SERVER } else { Join-Path $Root "runtime\llama\llama-server.exe" }
$ModelsDir = if ($env:SHOTSAGE_MODELS_DIR) { $env:SHOTSAGE_MODELS_DIR } else { Join-Path $Root "models" }
$VlModel = Join-Path $ModelsDir "qwen2.5-vl-7b\Qwen2.5-VL-7B-Instruct-Q4_K_M.gguf"
$Mmproj = Join-Path $ModelsDir "qwen2.5-vl-7b\mmproj-F16.gguf"
$EmbModel = Join-Path $ModelsDir "embeddinggemma\embeddinggemma-300M-Q8_0.gguf"

Write-Host "启动 Qwen2.5-VL :8080 ..."
Start-Process -FilePath $Llama -WindowStyle Hidden -ArgumentList @(
  "-m", "`"$VlModel`"", "--mmproj", "`"$Mmproj`"",
  "--host", "127.0.0.1", "--port", "8080", "-ngl", "99", "-c", "8192", "--log-disable"
)
Write-Host "启动 EmbeddingGemma :8081 ..."
Start-Process -FilePath $Llama -WindowStyle Hidden -ArgumentList @(
  "-m", "`"$EmbModel`"",
  "--host", "127.0.0.1", "--port", "8081", "--embeddings", "--pooling", "mean", "-ngl", "99", "--log-disable"
)
Write-Host "已拉起。健康检查："
Start-Sleep -Seconds 6
foreach ($u in @("http://127.0.0.1:8080/health", "http://127.0.0.1:8081/health")) {
  try { (Invoke-WebRequest -UseBasicParsing -Uri $u -TimeoutSec 5).Content } catch { "$u 未就绪: $($_.Exception.Message)" }
}

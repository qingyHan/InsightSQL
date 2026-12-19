#!/bin/bash
# 覆盖本地 LM Studio 配置引导入口，用于 InsightSQL 本地模型测试。

set -e

# Colors for output
GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo -e "${BLUE}═══════════════════════════════════════════════════════${NC}"
echo -e "${BLUE}InsightSQL + LMStudio Setup Helper${NC}"
echo -e "${BLUE}═══════════════════════════════════════════════════════${NC}"
echo ""

# Step 1: Check OS
OS="$(uname -s)"
case "${OS}" in
    Linux*)     PLATFORM="Linux";;
    Darwin*)    PLATFORM="Mac";;
    MINGW*)     PLATFORM="Windows";;
    *)          PLATFORM="UNKNOWN";;
esac

echo -e "${GREEN}✓${NC} Detected OS: ${PLATFORM}"

# Step 2: Check for GPU
if command -v nvidia-smi &> /dev/null; then
    GPU=$(nvidia-smi --query-gpu=name --format=csv,noheader | head -1)
    VRAM=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader | head -1)
    echo -e "${GREEN}✓${NC} GPU detected: ${GPU} (${VRAM})"
else
    echo -e "${YELLOW}⚠${NC} GPU not detected - will use CPU (slower)"
fi

echo ""
echo -e "${BLUE}Step 1: Download LMStudio${NC}"
echo "  Windows/Mac: Visit https://lmstudio.ai"
echo "  Linux: Use AppImage from https://lmstudio.ai"
echo ""

read -p "Have you installed LMStudio? (y/n) " -n 1 -r
echo
if [[ ! $REPLY =~ ^[Yy]$ ]]; then
    echo "Please install LMStudio first, then run this script again."
    exit 1
fi

echo -e "${BLUE}Step 2: Verify LMStudio Installation${NC}"
if command -v lm-studio &> /dev/null; then
    echo -e "${GREEN}✓${NC} LMStudio CLI found"
else
    echo -e "${YELLOW}⚠${NC} LMStudio CLI not in PATH"
    echo "  This is OK - use the GUI instead"
fi

echo ""
echo -e "${BLUE}Step 3: Create InsightSQL Configuration${NC}"

# Create .env file if it doesn't exist
if [ ! -f ".env" ]; then
    cat > .env << 'EOF'
# LLM Configuration for LMStudio
INSIGHTSQL_LLM_BACKEND=local
INSIGHTSQL_LOCAL_LLM_BASE_URL=http://127.0.0.1:8001/v1
INSIGHTSQL_LOCAL_LLM_MODEL=qwen2.5-coder-7b-q4_k_m
INSIGHTSQL_LOCAL_LLM_API_KEY=
INSIGHTSQL_LLM_TEMPERATURE=0.1
INSIGHTSQL_LLM_MAX_TOKENS=512
INSIGHTSQL_LLM_TIMEOUT_SECONDS=60

# Optional: Ollama fallback
# INSIGHTSQL_OLLAMA_BASE_URL=http://127.0.0.1:11434
# INSIGHTSQL_OLLAMA_MODEL=xiyan_sql_finetuned
EOF
    echo -e "${GREEN}✓${NC} Created .env file"
else
    echo -e "${YELLOW}✓${NC} .env already exists (not overwriting)"
fi

echo ""
echo -e "${BLUE}Step 4: Test LMStudio Connection${NC}"

echo "  Starting test in 5 seconds..."
echo "  1. Launch LMStudio GUI"
echo "  2. Go to: Developer → Start Server"
echo "  3. Wait for: 'Server started at http://127.0.0.1:8001'"
echo ""

read -p "Press Enter when LMStudio server is running... "

# Test connection
if curl -s http://127.0.0.1:8001/v1/models > /dev/null 2>&1; then
    echo -e "${GREEN}✓${NC} Connection successful!"

    # Get available models
    MODELS=$(curl -s http://127.0.0.1:8001/v1/models | grep -o '"id":"[^"]*' | cut -d'"' -f4)
    echo -e "${GREEN}✓${NC} Available models:"
    echo "$MODELS" | sed 's/^/    - /'
else
    echo -e "${YELLOW}✗${NC} Could not connect to LMStudio on port 8001"
    echo "  Make sure LMStudio is running and server is started"
    exit 1
fi

echo ""
echo -e "${BLUE}Step 5: Start InsightSQL Backend${NC}"

if [ -f "apps/api/app/main.py" ]; then
    echo -e "${GREEN}✓${NC} Found backend directory"
    echo ""
    echo "  To start the backend, run:"
    echo "    cd apps/api"
    echo "    uv run python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000"
    echo ""
else
    echo -e "${YELLOW}⚠${NC} Could not find backend directory"
    echo "  Make sure you're in the InsightSQL root directory"
fi

echo ""
echo -e "${BLUE}Step 6: Quick Verification${NC}"

read -p "Start InsightSQL backend now? (y/n) " -n 1 -r
echo
if [[ $REPLY =~ ^[Yy]$ ]]; then
    if [ -f "apps/api/app/main.py" ]; then
        cd apps/api
        uv run python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
    fi
else
    echo -e "${GREEN}✓${NC} Setup complete!"
    echo ""
    echo "Next steps:"
    echo "  1. Start InsightSQL backend:"
    echo "     cd apps/api && uv run python -m uvicorn app.main:app --reload"
    echo ""
    echo "  2. Test LLM endpoint:"
    echo "     curl http://127.0.0.1:8000/api/system/llm-status"
    echo ""
    echo "  3. Start frontend:"
    echo "     cd apps/web && npm run dev"
    echo ""
    echo "For more details, see:"
    echo "  docs/operations/"
fi

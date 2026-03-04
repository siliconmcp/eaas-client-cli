# Evaluation-As-A-Service Command Line Client

## Description
- Command line client to run evaluation of HDL code.
- Connects to EAAS MCP server with commands to download evaluation testcases.
- Use your agents to complete tasks and submit to EAAS MCP server for evaluation.
- Evaluation runs in offline batch mode, with notification via email when results are available

## Setup

```
clone this repository
uv venv
source .venv/bin/activate
uv sync
```

## Usage

### Authentication

```bash
# Via environment variable
export EAAS_AUTH_TOKEN=eas_your_token_here
python eaas_client.py list-evals

# Via CLI argument (overrides env var)
python eaas_client.py --auth-token eas_your_token_here list-evals
```

### Commands

```bash
usage: ./eaas_client.py.py [-h] [--server SERVER]
                      {list-evals,list-testcases,get-testcase,get-all-testcases,create-session,delete-session,submit-all-results,get-session-jobs,get-session-result} ...

EAAS Client - Interact with the EAAS MCP Server

positional arguments:
  {list-evals,list-testcases,get-testcase,get-all-testcases,create-session,delete-session,submit-all-results,get-session-jobs,get-session-result}
                        Command to execute
    list-evals          List all available evaluations
    list-testcases      List test cases for a specific evaluation
    get-testcase        Download a single test case
    get-all-testcases   Download all test cases for an evaluation
    create-session      Create a new evaluation session with the specified
                        name
    delete-session      Delete an evaluation session and all associated jobs
    submit-all-results  Submit results for all test cases in an evaluation
    get-session-jobs    Get all jobs for a session
    get-session-result  Get aggregated results for all jobs in a session

options:
  -h, --help            show this help message and exit
  --server SERVER       EAAS MCP server URL (default: http://localhost:8000)

Examples (using local server)
  # List all available evaluations
  ./eaas_client.py.py list-evals

  # List test cases for a specific evaluation
  ./eaas_client.py.py list-testcases tbench-eval

  # Download a single test case
  ./eaas_client.py.py get-testcase tbench-eval train_991

  # Download all test cases for an evaluation
  ./eaas_client.py.py get-all-testcases tbench-eval --output ./downloads

  # Create a evaluation session with a unique name
  ./eaas_client.py.py create-session "my-evaluation-run"
```

## Complete instructions for Evaluation

### Example: Qwen Code generation using Ollama

```bash
export OPENAI_API_KEY="dont_care"
export OPENAI_BASE_URL=http://127.0.0.1:11434/v1

cd downloads/tbench-eval

for t in *; do
echo "******** START with testcase: $t **************"

cd $t

#qwen in yolo mode with qwen3-coder model
qwen -y -m qwen3-coder:30b "follow the instructions in prompt.txt"

echo "******** DONE with testcase: $t **************"
cd ..

done
```

## Submit results
```bash
  # Submit results using the pre-created session
  ./eaas_client.py.py submit-all-results tbench-eval --results-dir ./downloads --session-name my-evaluation-run

  # OR submit results and create session automatically
  ./eaas_client.py.py submit-all-results tbench-eval --results-dir ./downloads --session-name-arg "my-evaluation-run2"

  # Check status of all jobs in a session
  ./eaas_client.py.py get-session-jobs <session-name>

  # Get aggregated results for entire session
  ./eaas_client.py.py get-session-result <session-name>

  # Get results and receive email when all jobs complete
  ./eaas_client.py.py get-session-result <session-name> --notify your-email@example.com

    # Delete an evaluation session and all its jobs
  ./eaas_client.py.py delete-session "my-evaluation-run"
        
```

### Running Client on Windows
- Looks like the fastmacp module has issues with Python 3.14 in windows

```bash
uv venv --python 3.12
source .venv/Scripts/activate
uv pip install fastmcp
```

Run script with python and not python3
```bash
.venv/Scripts/python.exe eaas_client.py -h
```

or edit eaas_client.py
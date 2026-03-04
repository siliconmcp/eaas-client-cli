#!/usr/bin/env python3
"""
EAAS Client - CLI tool to interact with the EAAS MCP Server.
Provides commands to:
  - List evaluations and test cases
  - Download test cases
  - Submit results for evaluation
  - Check job status
"""

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from typing import List, Dict, Any

from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport


class EAASClient:
    """Client for interacting with EAAS MCP Server."""

    def __init__(self, server_url: str = "http://localhost:8000", auth_token: str = None):
        """
        Initialize the EAAS client.

        Args:
            server_url: Base URL of the EAAS MCP server
            auth_token: Bearer token for authentication.
                        Falls back to EAAS_AUTH_TOKEN env var.
        """
        self.server_url = server_url.rstrip('/')
        self.auth_token = auth_token or os.getenv("EAAS_AUTH_TOKEN")
        self.mcp_url = self.server_url
        self.transport = StreamableHttpTransport(
            url=self.mcp_url,
            auth=self.auth_token,
        )
        self.client = Client(self.transport)

    async def _call_tool(self, tool_name: str, arguments: Dict[str, Any] = None) -> Any:
        """
        Call an MCP tool on the server.

        Args:
            tool_name: Name of the tool to call
            arguments: Arguments to pass to the tool

        Returns:
            Tool result

        Raises:
            Exception: If the tool call fails
        """
        try:
            result = await self.client.call_tool(tool_name, arguments or {})

            # Extract content from result
            if hasattr(result, 'content'):
                # If content is a list, get first item
                if isinstance(result.content, list) and len(result.content) > 0:
                    content = result.content[0]
                    # If content has text attribute, return that
                    if hasattr(content, 'text'):
                        # Try to parse as JSON
                        try:
                            return json.loads(content.text)
                        except json.JSONDecodeError:
                            return content.text
                    return content
                return result.content

            return result

        except Exception as e:
            raise Exception(f"Failed to call tool '{tool_name}': {e}")

    async def list_evals(self) -> List[Dict[str, Any]]:
        """
        List all available evaluations.

        Returns:
            List of evaluation metadata
        """
        return await self._call_tool("list_evals")

    async def list_eval_testcases(self, eval_name: str) -> List[str]:
        """
        List all test cases for a specific evaluation.

        Args:
            eval_name: Name of the evaluation

        Returns:
            List of test case names
        """
        return await self._call_tool("list_eval_testcases", {"eval_name": eval_name})

    async def get_eval_testcase(self, eval_name: str, testcase_name: str) -> List[Dict[str, str]]:
        """
        Get test case data files.

        Args:
            eval_name: Name of the evaluation
            testcase_name: Name of the test case

        Returns:
            List of file resources with filename and content
        """
        return await self._call_tool(
            "get_eval_testcase",
            {"eval_name": eval_name, "testcase_name": testcase_name}
        )

    async def create_session(self, name: str = "cli-session") -> Dict[str, str]:
        """
        Create a new evaluation session.

        Args:
            name: Name for the session

        Returns:
            Dictionary with session_name
        """
        return await self._call_tool("create_eval_session", {"name": name})

    async def delete_session(self, session_name: str) -> Dict[str, Any]:
        """
        Delete an evaluation session and all associated jobs.

        Args:
            session_name: Session name to delete

        Returns:
            Dictionary with deletion status and message
        """
        return await self._call_tool("delete_eval_session", {"session_name": session_name})

    def _extract_output_files_list(self, testcase_files: List[Dict[str, str]]) -> List[str]:
        """
        Extract the list of required output files from test case files.

        Args:
            testcase_files: List of test case files

        Returns:
            List of required output filenames
        """
        for file_data in testcase_files:
            if file_data.get('filename') == 'output_files.list':
                content = file_data.get('content', '')
                return [line.strip() for line in content.split('\n') if line.strip()]
        return []

    async def submit_testcase_result(
        self,
        session_name: str,
        eval_name: str,
        testcase_name: str,
        results_dir: Path
    ) -> Dict[str, Any]:
        """
        Submit results for a single test case.

        Args:
            session_name: Session name identifier
            eval_name: Name of the evaluation
            testcase_name: Name of the test case
            results_dir: Directory containing result files for this testcase

        Returns:
            Job information
        """
        # Get testcase files to read output_files.list
        testcase_files = await self.get_eval_testcase(eval_name, testcase_name)

        # Extract required output files
        required_files = self._extract_output_files_list(testcase_files)

        if not required_files:
            raise ValueError(f"No output_files.list found for {testcase_name}")

        # Read the required files from results_dir
        result_files = []
        missing_files = []

        for filename in required_files:
            file_path = results_dir / filename
            if not file_path.exists():
                missing_files.append(filename)
            else:
                try:
                    with open(file_path, 'r', encoding='utf-8') as f:
                        result_files.append({
                            "filename": filename,
                            "content": f.read()
                        })
                except Exception as e:
                    print(f"    Warning: Error reading {filename}: {e}")
                    missing_files.append(filename)

        if missing_files:
            raise FileNotFoundError(
                f"Required files not found in {results_dir}: {missing_files}"
            )

        # Submit to server
        return await self._call_tool(
            "submit_result",
            {
                "session_name": session_name,
                "eval_name": eval_name,
                "testcase_name": testcase_name,
                "result_files": result_files
            }
        )

    async def submit_all_results(
        self,
        eval_name: str,
        results_dir: str = ".",
        session_name_arg: str = "cli-batch-submission",
        session_name: str = None
    ):
        """
        Submit results for all test cases in an evaluation.

        Args:
            eval_name: Name of the evaluation
            results_dir: Base directory containing results (should have eval-name/testcase-name/ structure)
            session_name_arg: Name for the evaluation session (used only if session_name not provided)
            session_name: Optional pre-created session name to use
        """
        print(f"Submitting results for evaluation: {eval_name}")

        # Use existing session or create new one
        if session_name:
            print(f"\nUsing existing session: {session_name}")
            # Get session info to verify it exists
            session_info = await self._call_tool("get_session_jobs", {"session_name": session_name})
            print(f"  Session Name: {session_name}")
        else:
            # Create new session
            print("\nCreating evaluation session...")
            session_info = await self.create_session(session_name_arg)
            session_name = session_info['session_name']
            print(f"  Session Name: {session_name}")

        # Get list of test cases
        testcases = await self.list_eval_testcases(eval_name)

        if not testcases:
            print(f"No test cases found for evaluation: {eval_name}")
            return

        print(f"\nFound {len(testcases)} test cases")

        # Base results path
        base_path = Path(results_dir) / eval_name

        if not base_path.exists():
            print(f"Error: Results directory not found: {base_path}")
            return

        # Submit results for each test case
        success_count = 0
        fail_count = 0
        job_ids = []

        for testcase_name in testcases:
            try:
                print(f"\n  Submitting {testcase_name}...")

                testcase_results_dir = base_path / testcase_name

                if not testcase_results_dir.exists():
                    print(f"    ✗ Results directory not found: {testcase_results_dir}")
                    fail_count += 1
                    continue

                # Submit results
                job_info = await self.submit_testcase_result(
                    session_name,
                    eval_name,
                    testcase_name,
                    testcase_results_dir
                )

                job_id = job_info.get('job_id')
                job_ids.append(job_id)
                print(f"    ✓ Job {job_id} submitted")
                success_count += 1

            except Exception as e:
                print(f"    ✗ Error submitting {testcase_name}: {e}")
                fail_count += 1

        print(f"\n" + "="*60)
        print(f"Submission complete!")
        print(f"  Success: {success_count}/{len(testcases)}")
        print(f"  Failed:  {fail_count}/{len(testcases)}")
        print(f"  Session Name: {session_name}")
        print(f"  Job IDs: {job_ids}")
        print(f"\nUse 'get-session-jobs {session_name}' to check job status")

    async def download_all_testcases(self, eval_name: str, output_dir: str = "."):
        """
        Download all test cases for an evaluation.
        Creates a hierarchy: eval-name/testcase-name/files

        Args:
            eval_name: Name of the evaluation
            output_dir: Base directory for downloads (default: current directory)
        """
        print(f"Downloading all test cases for evaluation: {eval_name}")

        # Get list of test cases
        testcases = await self.list_eval_testcases(eval_name)

        if not testcases:
            print(f"No test cases found for evaluation: {eval_name}")
            return

        print(f"Found {len(testcases)} test cases")

        # Create base directory
        base_path = Path(output_dir) / eval_name
        base_path.mkdir(parents=True, exist_ok=True)

        # Download each test case
        success_count = 0
        fail_count = 0

        for testcase_name in testcases:
            try:
                print(f"\n  Downloading {testcase_name}...")

                # Get test case files
                files = await self.get_eval_testcase(eval_name, testcase_name)

                if not files:
                    print(f"    Warning: No files found for {testcase_name}")
                    continue

                # Create testcase directory
                testcase_dir = base_path / testcase_name
                testcase_dir.mkdir(parents=True, exist_ok=True)

                # Save each file
                for file_data in files:
                    filename = file_data.get("filename")
                    content = file_data.get("content")

                    if not filename or content is None:
                        print(f"    Warning: Invalid file data in {testcase_name}")
                        continue

                    file_path = testcase_dir / filename
                    with open(file_path, 'w', encoding='utf-8') as f:
                        f.write(content)

                    print(f"    ✓ {filename}")

                success_count += 1

            except Exception as e:
                print(f"    ✗ Error downloading {testcase_name}: {e}")
                fail_count += 1

        print(f"\n" + "="*60)
        print(f"Download complete!")
        print(f"  Success: {success_count}/{len(testcases)}")
        print(f"  Failed:  {fail_count}/{len(testcases)}")
        print(f"  Output directory: {base_path}")


async def async_main(args):
    """Async main function to handle client operations."""
    # Initialize client with optional auth token
    try:
        client = EAASClient(args.server, auth_token=args.auth_token)
    except Exception as e:
        print(f"Error: Failed to initialize client: {e}", file=sys.stderr)
        return 1

    # Execute command using context manager
    try:
        async with client.client:
            if args.command == 'list-evals':
                evals = await client.list_evals()
                print(json.dumps(evals, indent=2))

            elif args.command == 'list-testcases':
                testcases = await client.list_eval_testcases(args.eval_name)
                print(json.dumps(testcases, indent=2))

            elif args.command == 'get-testcase':
                files = await client.get_eval_testcase(args.eval_name, args.testcase_name)

                # Create output directory structure
                output_path = Path(args.output) / args.eval_name / args.testcase_name
                output_path.mkdir(parents=True, exist_ok=True)

                # Save files
                for file_data in files:
                    filename = file_data.get("filename")
                    content = file_data.get("content")

                    if not filename or content is None:
                        print(f"Warning: Invalid file data", file=sys.stderr)
                        continue

                    file_path = output_path / filename
                    with open(file_path, 'w', encoding='utf-8') as f:
                        f.write(content)

                    print(f"✓ {filename}")

                print(f"\nFiles saved to: {output_path}")

            elif args.command == 'get-all-testcases':
                await client.download_all_testcases(args.eval_name, args.output)

            elif args.command == 'submit-all-results':
                await client.submit_all_results(
                    args.eval_name,
                    args.results_dir,
                    args.session_name_arg,
                    args.session_name if hasattr(args, 'session_name') else None
                )

            elif args.command == 'create-session':
                session_info = await client.create_session(args.name)
                print(f"Session created successfully!")
                print(f"  Session Name: {session_info['session_name']}")
                print(f"\nUse this session_name when submitting results.")

            elif args.command == 'delete-session':
                result = await client.delete_session(args.session_name)
                if result.get('success'):
                    print(f"✓ {result.get('message')}")
                else:
                    print(f"✗ {result.get('message')}", file=sys.stderr)
                    return 1

            elif args.command == 'get-session-jobs':
                result = await client._call_tool("get_session_jobs", {"session_name": args.session_name})
                print(json.dumps(result, indent=2))

            elif args.command == 'get-session-result':
                # Prepare arguments for get_session_result
                tool_args = {"session_name": args.session_name}
                if hasattr(args, 'notify') and args.notify:
                    tool_args["notify"] = args.notify

                result = await client._call_tool("get_session_result", tool_args)

                # Display result summary
                print(f"\nSession Results:")
                print(f"  Session Name: {result.get('session-name', 'unknown')}")
                print(f"  Evaluation: {result.get('eval-name', 'unknown')}")
                print(f"  Total Jobs: {result.get('num_jobs', 0)}")
                print(f"  Jobs Pending: {result.get('jobs_pending', 0)}")

                if result.get('jobs_pending', 0) > 0:
                    print(f"\n⏳ {result['jobs_pending']} job(s) still pending/running")
                    if hasattr(args, 'notify') and args.notify:
                        print(f"📧 Email notification will be sent to {args.notify} when all jobs complete")
                else:
                    print(f"\n✓ All jobs completed!")
                    results = result.get('result', [])
                    print(f"\nResults available: {len(results)} test case(s)")

                # Print full JSON for detailed inspection
                print(f"\nFull Response:")
                print(json.dumps(result, indent=2))

    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1

    return 0


def main():
    """Main CLI entry point."""
    parser = argparse.ArgumentParser(
        description="EAAS Client - Interact with the EAAS MCP Server",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # List all available evaluations
  %(prog)s list-evals

  # List test cases for a specific evaluation
  %(prog)s list-testcases tbench-eval

  # Download a single test case
  %(prog)s get-testcase tbench-eval train_991

  # Download all test cases for an evaluation
  %(prog)s get-all-testcases tbench-eval --output ./downloads

  # Create a evaluation session with a unique name
  %(prog)s create-session "my-evaluation-run"

  # Delete an evaluation session and all its jobs
  %(prog)s delete-session "my-evaluation-run"

  # Submit results using the pre-created session
  %(prog)s submit-all-results tbench-eval --results-dir ./my-results --session-name <session-name>

  # OR submit results and create session automatically
  %(prog)s submit-all-results tbench-eval --results-dir ./my-results --session-name-arg "my-eval-run"

  # Check status of all jobs in a session
  %(prog)s get-session-jobs <session-name>

  # Get aggregated results for entire session
  %(prog)s get-session-result <session-name>

  # Get results and receive email when all jobs complete
  %(prog)s get-session-result <session-name> --notify your-email@example.com
        """
    )

    parser.add_argument(
        '--server',
        default='http://localhost:8000',
        help='EAAS MCP server URL (default: http://localhost:8000)'
    )

    parser.add_argument(
        '--auth-token',
        default=None,
        help='Bearer token for authentication (default: EAAS_AUTH_TOKEN env var)'
    )

    subparsers = parser.add_subparsers(dest='command', help='Command to execute')
    subparsers.required = True

    # list-evals command
    subparsers.add_parser(
        'list-evals',
        help='List all available evaluations'
    )

    # list-testcases command
    parser_list_testcases = subparsers.add_parser(
        'list-testcases',
        help='List test cases for a specific evaluation'
    )
    parser_list_testcases.add_argument(
        'eval_name',
        help='Name of the evaluation'
    )

    # get-testcase command
    parser_get_testcase = subparsers.add_parser(
        'get-testcase',
        help='Download a single test case'
    )
    parser_get_testcase.add_argument(
        'eval_name',
        help='Name of the evaluation'
    )
    parser_get_testcase.add_argument(
        'testcase_name',
        help='Name of the test case'
    )
    parser_get_testcase.add_argument(
        '--output',
        default='.',
        help='Output directory (default: current directory)'
    )

    # get-all-testcases command
    parser_get_all = subparsers.add_parser(
        'get-all-testcases',
        help='Download all test cases for an evaluation'
    )
    parser_get_all.add_argument(
        'eval_name',
        help='Name of the evaluation'
    )
    parser_get_all.add_argument(
        '--output',
        default='.',
        help='Output directory (default: current directory)'
    )

    # create-session command
    parser_create_session = subparsers.add_parser(
        'create-session',
        help='Create a new evaluation session with the specified name'
    )
    parser_create_session.add_argument(
        'name',
        help='Name for the evaluation session (must be unique)'
    )

    # delete-session command
    parser_delete_session = subparsers.add_parser(
        'delete-session',
        help='Delete an evaluation session and all associated jobs'
    )
    parser_delete_session.add_argument(
        'session_name',
        help='Session name to delete'
    )

    # submit-all-results command
    parser_submit_all = subparsers.add_parser(
        'submit-all-results',
        help='Submit results for all test cases in an evaluation'
    )
    parser_submit_all.add_argument(
        'eval_name',
        help='Name of the evaluation'
    )
    parser_submit_all.add_argument(
        '--results-dir',
        default='.',
        help='Base directory containing results (default: current directory)'
    )
    parser_submit_all.add_argument(
        '--session-name-arg',
        default='cli-batch-submission',
        help='Name for the evaluation session (default: cli-batch-submission)'
    )
    parser_submit_all.add_argument(
        '--session-name',
        default=None,
        help='Use an existing session name instead of creating a new one'
    )

    # get-session-jobs command
    parser_session_jobs = subparsers.add_parser(
        'get-session-jobs',
        help='Get all jobs for a session'
    )
    parser_session_jobs.add_argument(
        'session_name',
        help='Session Name'
    )

    # get-session-result command
    parser_session_result = subparsers.add_parser(
        'get-session-result',
        help='Get aggregated results for all jobs in a session'
    )
    parser_session_result.add_argument(
        'session_name',
        help='Session Name'
    )
    parser_session_result.add_argument(
        '--notify',
        default=None,
        help='Email address to notify when all jobs complete (optional)'
    )

    args = parser.parse_args()

    # Run async main
    exit_code = asyncio.run(async_main(args))
    sys.exit(exit_code)


if __name__ == "__main__":
    main()

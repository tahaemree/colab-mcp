from typing import Literal

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError


def offline_tools() -> FastMCP:
    """Mirror Colab's seven cell signatures for clients that list tools only once."""
    app = FastMCP()
    message = "Call open_colab_browser_connection first."

    @app.tool
    def get_cells(
        cellIndexStart: int | None = None,
        cellIndexEnd: int | None = None,
        includeOutputs: bool = False,
    ):
        """Read cells and IDs in a zero-based inclusive range. Omit bounds for all."""
        raise ToolError(message)

    @app.tool
    def add_code_cell(
        cellIndex: int, language: Literal["python", "r", "julia"], code: str
    ):
        """Insert a code cell at a zero-based index."""
        raise ToolError(message)

    @app.tool
    def add_text_cell(cellIndex: int, content: str):
        """Insert a Markdown cell at a zero-based index."""
        raise ToolError(message)

    @app.tool
    def update_cell(cellId: str, content: str):
        """Replace cell content by ID."""
        raise ToolError(message)

    @app.tool
    def move_cell(cellId: str, cellIndex: int):
        """Move a cell to a zero-based index."""
        raise ToolError(message)

    @app.tool
    def delete_cell(cellId: str):
        """Delete a cell by ID."""
        raise ToolError(message)

    @app.tool
    def run_code_cell(cellId: str):
        """Execute a cell and wait. Use start_cell_run for long runs."""
        raise ToolError(message)

    return app

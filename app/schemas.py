from enum import Enum
from pydantic import BaseModel, Field

# verify that input is RGB format to avoid user breaking the code flow.
class RGBInput(BaseModel):
    r: float = Field(..., ge=0, le=255, description="Red channel (0-255)")
    g: float = Field(..., ge=0, le=255, description="Green channel (0-255)")
    b: float = Field(..., ge=0, le=255, description="Blue channel (0-255)")

# same for yuv.
class YUVOutput(BaseModel):
    y: float
    u: float
    v: float

# allow the user to choose between these chroma subsampling values. (clickable dropdown menu)
class ChromaMode(str, Enum):
    yuv444 = "4:4:4"
    yuv422 = "4:2:2"
    yuv420 = "4:2:0"

# what the jpeg encoder (mini-jpeg) will return
class JPEGEncodeOutput(BaseModel):
    original_size_bytes: int
    encoded_size_bytes: int
    psnr_db: float
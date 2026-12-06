#!/bin/bash
# Blender launcher used by the render tools. Set BLENDER to your Blender 4.2+ binary if it isn't on PATH.
exec "${BLENDER:-blender}" "$@"

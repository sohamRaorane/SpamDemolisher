# https://github.com/facelessuser/soupsieve/pull/399

A positive index larger than the sibling count should select nothing, even beyond the integer digit limit. See the added clamping assertions.

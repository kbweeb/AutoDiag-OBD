package com.autodiag.backend.dto;

import jakarta.validation.constraints.Size;

/** Optional body for POST /vehicles/{id}/diagnose — lets the driver ask a free-text question. */
public record DiagnoseCommand(
        @Size(max = 500) String question
) {}

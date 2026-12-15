package com.autodiag.backend.controller;

import com.autodiag.backend.client.AiServiceClient;
import com.autodiag.backend.exception.NotFoundException;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

/** The fine-tuned RAG writer's version of a diagnosis summary (see writeupId in the diagnose response). */
@RestController
@RequestMapping("/api/v1/writeups")
public class WriteupController {

    private final AiServiceClient aiClient;

    public WriteupController(AiServiceClient aiClient) {
        this.aiClient = aiClient;
    }

    /** status: queued, writing, done (text set), rejected (failed the grounding check) or failed. */
    @GetMapping("/{writeupId}")
    public Map<String, Object> writeup(@PathVariable String writeupId) {
        Map<String, Object> job = aiClient.writeup(writeupId);
        if (job == null) {
            throw new NotFoundException("Unknown or expired write-up " + writeupId);
        }
        return job;
    }
}

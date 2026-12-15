package com.autodiag.backend.client;

import com.autodiag.backend.config.AiServiceProperties;
import com.autodiag.backend.dto.CauseOption;
import com.autodiag.backend.dto.DiagnosisRequest;
import com.autodiag.backend.dto.DiagnosisResponse;
import com.autodiag.backend.exception.AiServiceUnavailableException;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.http.MediaType;
import org.springframework.http.client.JdkClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.HttpClientErrorException;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;

import java.net.http.HttpClient;
import java.time.Duration;
import java.util.List;
import java.util.Map;

/** Talks to the FastAPI diagnosis service (ai-service/). */
@Component
public class AiServiceClient {

    private final RestClient restClient;

    public AiServiceClient(AiServiceProperties props) {
        // uvicorn doesn't support the HTTP/2 upgrade the JDK client attempts by default
        HttpClient http = HttpClient.newBuilder()
                .version(HttpClient.Version.HTTP_1_1)
                .connectTimeout(Duration.ofSeconds(5))
                .build();
        JdkClientHttpRequestFactory factory = new JdkClientHttpRequestFactory(http);
        factory.setReadTimeout(Duration.ofSeconds(props.timeoutSeconds()));

        this.restClient = RestClient.builder()
                .baseUrl(props.baseUrl())
                .requestFactory(factory)
                .build();
    }

    public DiagnosisResponse diagnose(DiagnosisRequest request) {
        try {
            return restClient.post()
                    .uri("/diagnose")
                    .contentType(MediaType.APPLICATION_JSON)
                    .body(request)
                    .retrieve()
                    .body(DiagnosisResponse.class);
        } catch (RestClientException ex) {
            throw new AiServiceUnavailableException(
                    "AI diagnosis service is not reachable. Start it with scripts\\start-ai.bat", ex);
        }
    }

    /** The RAG writer's background write-up for a diagnosis; null when it is unknown or expired. */
    public Map<String, Object> writeup(String writeupId) {
        try {
            return restClient.get()
                    .uri("/writeup/{id}", writeupId)
                    .retrieve()
                    .body(new ParameterizedTypeReference<Map<String, Object>>() {});
        } catch (HttpClientErrorException.NotFound ex) {
            return null;
        } catch (RestClientException ex) {
            throw new AiServiceUnavailableException("AI diagnosis service is not reachable.", ex);
        }
    }

    public List<CauseOption> causes() {
        try {
            return restClient.get()
                    .uri("/causes")
                    .retrieve()
                    .body(new ParameterizedTypeReference<List<CauseOption>>() {});
        } catch (RestClientException ex) {
            throw new AiServiceUnavailableException(
                    "AI diagnosis service is not reachable. Start it with scripts\\start-ai.bat", ex);
        }
    }
}

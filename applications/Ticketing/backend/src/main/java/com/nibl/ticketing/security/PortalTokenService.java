package com.nibl.ticketing.security;

import io.jsonwebtoken.Claims;
import io.jsonwebtoken.JwtException;
import io.jsonwebtoken.Jwts;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

import javax.crypto.SecretKey;
import javax.crypto.spec.SecretKeySpec;
import java.nio.charset.StandardCharsets;

/**
 * Checks the NIBL portal access token:
 *   {"sub": "<portal user uuid>", "type": "access", "exp": ...}  HS256, key = portal JWT_SECRET_KEY
 * The same token every NIBL application accepts (see shared/documentation/ARCHITECTURE.md, section 3).
 */
@Service
public class PortalTokenService {

    private final SecretKey key;

    public PortalTokenService(@Value("${portal.jwt-secret:}") String secret) {
        if (secret == null || secret.isBlank()) {
            throw new IllegalStateException("PORTAL_JWT_SECRET is not set in applications/Ticketing/backend/.env "
                    + "(it must be the same value as the portal's JWT_SECRET_KEY).");
        }
        byte[] bytes = secret.getBytes(StandardCharsets.UTF_8);
        if (bytes.length < 32) {
            throw new IllegalStateException("PORTAL_JWT_SECRET must be at least 32 characters (HS256).");
        }
        // python-jose signs with the UTF-8 bytes of the secret - use exactly the same bytes, as an HS256 key.
        this.key = new SecretKeySpec(bytes, "HmacSHA256");
    }

    /** The portal user id, or null when the token is invalid, expired or not an access token. */
    public String accessSubject(String token) {
        try {
            Claims c = Jwts.parser().verifyWith(key).build().parseSignedClaims(token).getPayload();
            if (!"access".equals(c.get("type", String.class))) return null;
            String sub = c.getSubject();
            return (sub == null || sub.isBlank()) ? null : sub;
        } catch (JwtException | IllegalArgumentException e) {
            return null;
        }
    }
}

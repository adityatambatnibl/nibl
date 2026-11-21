package com.nibl.ticketing.security;

import com.nibl.ticketing.entity.User;
import com.nibl.ticketing.repository.UserRepository;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import lombok.RequiredArgsConstructor;
import org.springframework.http.MediaType;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.web.authentication.WebAuthenticationDetailsSource;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

import java.io.IOException;

/**
 * Who is calling? The browser sends the NIBL portal access token (Bearer).
 * Valid token + APPROVED, active user here  -> signed in with the IT Support role.
 * Valid token but not approved / not created  -> 403 with a message the screen shows.
 * Missing / expired token                      -> not signed in (401; the screen refreshes the token).
 */
@Component
@RequiredArgsConstructor
public class JwtAuthenticationFilter extends OncePerRequestFilter {

    private final PortalTokenService tokens;
    private final UserRepository users;

    @Override
    protected boolean shouldNotFilter(HttpServletRequest request) {
        String p = request.getServletPath();
        return p.startsWith("/api/portal/") || p.equals("/api/health") || p.startsWith("/ws-ticketing");
    }

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
            throws ServletException, IOException {

        String header = request.getHeader("Authorization");
        if (header == null || !header.startsWith("Bearer ")) {
            chain.doFilter(request, response);
            return;
        }
        String portalId = tokens.accessSubject(header.substring(7).trim());
        if (portalId == null) {
            chain.doFilter(request, response);          // -> 401
            return;
        }
        User user = users.findByPortalId(portalId).orElse(null);
        String access = user == null ? "missing" : user.portalAccess();
        if (!"approved".equals(access)) {
            deny(response, access);
            return;
        }
        var auth = new UsernamePasswordAuthenticationToken(user, null, user.getAuthorities());
        auth.setDetails(new WebAuthenticationDetailsSource().buildDetails(request));
        SecurityContextHolder.getContext().setAuthentication(auth);
        chain.doFilter(request, response);
    }

    private static void deny(HttpServletResponse response, String access) throws IOException {
        String message = switch (access) {
            case "rejected" -> "Your access request for IT Support was rejected. Please contact the IT Support administrator.";
            case "inactive" -> "Your IT Support account is inactive. Please contact the IT Support administrator.";
            case "missing" -> "Your IT Support account is being set up. Please open it again from the portal in a minute.";
            default -> "Your access to IT Support is waiting for approval by the IT Support administrator.";
        };
        response.setStatus(HttpServletResponse.SC_FORBIDDEN);
        response.setContentType(MediaType.APPLICATION_JSON_VALUE);
        response.setCharacterEncoding("UTF-8");
        response.getWriter().write("{\"access\":\"" + access + "\",\"message\":\"" + message + "\"}");
    }
}

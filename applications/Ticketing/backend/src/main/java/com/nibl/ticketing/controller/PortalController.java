package com.nibl.ticketing.controller;

import com.nibl.ticketing.entity.User;
import com.nibl.ticketing.enums.AccountStatus;
import com.nibl.ticketing.enums.Role;
import com.nibl.ticketing.repository.UserRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.messaging.simp.SimpMessagingTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

import java.security.MessageDigest;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.Map;
import java.util.UUID;

/**
 * NIBL portal integration - the two endpoints every NIBL application exposes.
 *
 *   POST /api/portal/users              create this person here as PENDING (idempotent)
 *   GET  /api/portal/access/{user_id}   approved | pending | rejected | inactive | missing
 *
 * Called only by the portal backend (server to server) with the X-Portal-Key header.
 */
@RestController
@RequestMapping("/api/portal")
@RequiredArgsConstructor
public class PortalController {

    private final UserRepository users;
    private final SimpMessagingTemplate messaging;

    @Value("${portal.service-key:}")
    private String serviceKey;

    @Value("${portal.admin-emails:}")
    private String adminEmails;

    private void checkKey(String key) {
        boolean ok = serviceKey != null && !serviceKey.isBlank() && key != null
                && MessageDigest.isEqual(serviceKey.getBytes(StandardCharsets.UTF_8), key.getBytes(StandardCharsets.UTF_8));
        if (!ok) throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "Invalid portal service key.");
    }

    private boolean isBootstrapAdmin(String email) {
        return Arrays.stream(adminEmails.split(",")).map(String::trim)
                .anyMatch(e -> !e.isEmpty() && e.equalsIgnoreCase(email));
    }

    public record PortalUser(String id, String full_name, String email, String employee_code, String department) {}

    @PostMapping("/users")
    @Transactional
    public Map<String, String> provision(@RequestBody PortalUser data,
                                         @RequestHeader(value = "X-Portal-Key", required = false) String key) {
        checkKey(key);
        if (data == null || data.id() == null || data.email() == null || data.email().isBlank()) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "id and email are required.");
        }
        String portalId = UUID.fromString(data.id()).toString();          // validates the UUID
        String email = data.email().trim().toLowerCase();

        User existing = users.findByPortalId(portalId)
                .or(() -> users.findByEmailIgnoreCase(email))              // someone created here before single sign-on
                .orElse(null);
        if (existing != null) {
            if (existing.getPortalId() == null) {                          // link the old account to the portal identity
                existing.setPortalId(portalId);
                if (existing.getEmployeeCode() == null) existing.setEmployeeCode(data.employee_code());
                users.save(existing);
            }
            return Map.of("status", "exists", "access", existing.portalAccess());
        }

        String[] name = splitName(data.full_name(), email);
        boolean admin = isBootstrapAdmin(email);
        User u = User.builder()
                .portalId(portalId)
                .email(email)
                .firstName(name[0])
                .lastName(name[1])
                .employeeCode(data.employee_code())
                .department(data.department())
                .role(admin ? Role.ADMIN : Role.USER)
                .status(admin ? AccountStatus.APPROVED : AccountStatus.PENDING)
                .active(true)
                .build();
        users.save(u);
        messaging.convertAndSend("/topic/users", Map.of("newAccessRequest", true));
        return Map.of("status", "created", "access", u.portalAccess());
    }

    @GetMapping("/access/{userId}")
    public Map<String, String> access(@PathVariable String userId,
                                      @RequestHeader(value = "X-Portal-Key", required = false) String key) {
        checkKey(key);
        return Map.of("access", users.findByPortalId(userId).map(User::portalAccess).orElse("missing"));
    }

    private static String[] splitName(String fullName, String email) {
        String n = fullName == null ? "" : fullName.trim().replaceAll("\\s+", " ");
        if (n.isEmpty()) n = email.substring(0, email.indexOf('@') > 0 ? email.indexOf('@') : email.length());
        int i = n.indexOf(' ');
        return i < 0 ? new String[]{n, ""} : new String[]{n.substring(0, i), n.substring(i + 1)};
    }
}

package com.nibl.ticketing.controller;

import com.nibl.ticketing.entity.User;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.LinkedHashMap;
import java.util.Map;

/** The signed-in person (from the portal token) and their IT Support role. Used by the screens on start. */
@RestController
public class MeController {

    @GetMapping("/api/auth/me")
    public Map<String, Object> me(@AuthenticationPrincipal User u) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("id", u.getId());
        m.put("role", u.getRole() == null ? "USER" : u.getRole().name());
        m.put("firstName", u.getFirstName());
        m.put("lastName", u.getLastName());
        m.put("email", u.getEmail());
        m.put("employeeCode", u.getEmployeeCode());
        m.put("mobileNo", u.getMobileNo());
        m.put("department", u.getDepartment());
        m.put("designation", u.getDesignation());
        return m;
    }

    @GetMapping("/api/health")
    public Map<String, String> health() {
        return Map.of("status", "ok");
    }
}

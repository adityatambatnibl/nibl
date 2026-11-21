package com.nibl.ticketing.controller;

import com.nibl.ticketing.dto.ProfileResponse;
import com.nibl.ticketing.entity.User;
import com.nibl.ticketing.enums.AccountStatus;
import com.nibl.ticketing.enums.Role;
import com.nibl.ticketing.repository.UserRepository;
import com.nibl.ticketing.service.UserService;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.messaging.simp.SimpMessagingTemplate;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

import java.util.List;
import java.util.Map;

/**
 * IT Support admin. People are no longer created here: they register once in the
 * NIBL portal, appear here as PENDING, and the admin approves them and sets the role.
 */
@RestController
@RequestMapping("/api/admin")
@RequiredArgsConstructor
public class AdminController {

    private final UserService userService;
    private final UserRepository users;
    private final SimpMessagingTemplate messaging;
    private final com.nibl.ticketing.service.EmailService email;

    /** E-mail settings (no password) and whether the last mail went out. */
    @GetMapping("/mail-status")
    public Map<String, Object> mailStatus() {
        return email.status();
    }

    public record MailTestRequest(String to) {}

    /** Sends one test mail now and returns the mail server's answer. */
    @PostMapping("/mail-test")
    public Map<String, Object> mailTest(@RequestBody(required = false) MailTestRequest req) {
        String to = req == null || req.to() == null || req.to().isBlank()
                ? userService.getLoggedInUser().getEmail() : req.to().trim().toLowerCase();
        if (!to.matches("^[^@\\s]+@nibl\\.in$")) throw bad("Test e-mails go to @nibl.in addresses only.");
        String error = email.sendTest(to);
        Map<String, Object> out = new java.util.LinkedHashMap<>(email.status());
        out.put("testTo", to);
        out.put("testOk", error == null);
        return out;
    }

    @GetMapping("/users")
    public List<User> getAllUsers() {
        return userService.getAllUsers();
    }

    public record ApprovalRequest(AccountStatus status, Role role) {}
    public record RoleRequest(Role role) {}
    public record ActiveRequest(Boolean active) {}

    /** Approve (optionally with a role) or reject an access request. */
    @PutMapping("/users/{id}/approval")
    public User approval(@PathVariable Long id, @RequestBody ApprovalRequest req) {
        if (req == null || req.status() == null) throw bad("status is required.");
        User u = editable(id);
        u.setStatus(req.status());
        if (req.role() != null) u.setRole(req.role());
        return save(u);
    }

    @PutMapping("/users/{id}/role")
    public User role(@PathVariable Long id, @RequestBody RoleRequest req) {
        if (req == null || req.role() == null) throw bad("role is required.");
        User u = editable(id);
        u.setRole(req.role());
        return save(u);
    }

    @PutMapping("/users/{id}/active")
    public User active(@PathVariable Long id, @RequestBody ActiveRequest req) {
        if (req == null || req.active() == null) throw bad("active is required.");
        User u = editable(id);
        u.setActive(req.active());
        return save(u);
    }

    @DeleteMapping("/users/{id}")
    public void deleteUser(@PathVariable Long id) {
        editable(id);
        userService.deleteUser(id);
    }

    @GetMapping("/profile")
    public ProfileResponse getProfile() {
        User user = userService.getLoggedInUser();
        return new ProfileResponse(user.getId(), user.getFirstName(), user.getLastName(), user.getEmail(),
                user.getMobileNo(), user.getDepartment(), user.getDesignation(), user.getRole().name());
    }

    /** An admin cannot lock themselves out (change own role / status / delete). */
    private User editable(Long id) {
        User me = userService.getLoggedInUser();
        if (me.getId().equals(id)) throw bad("You cannot change your own account. Ask another IT Support admin.");
        return users.findById(id).orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "User not found."));
    }

    private User save(User u) {
        User saved = users.save(u);
        messaging.convertAndSend("/topic/users", saved);
        return saved;
    }

    private static ResponseStatusException bad(String msg) {
        return new ResponseStatusException(HttpStatus.BAD_REQUEST, msg);
    }

    @ExceptionHandler(ResponseStatusException.class)
    public org.springframework.http.ResponseEntity<Map<String, String>> handle(ResponseStatusException e) {
        return org.springframework.http.ResponseEntity.status(e.getStatusCode())
                .body(Map.of("message", e.getReason() == null ? "Error" : e.getReason()));
    }
}

package com.nibl.ticketing.entity;

import com.fasterxml.jackson.annotation.JsonIgnore;
import com.nibl.ticketing.enums.AccountStatus;
import com.nibl.ticketing.enums.Role;
import jakarta.persistence.*;
import lombok.*;
import org.springframework.security.core.GrantedAuthority;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.security.core.userdetails.UserDetails;

import java.util.ArrayList;
import java.util.Collection;
import java.util.List;

@Entity
@Table(name = "users")
@Getter
@Setter
@NoArgsConstructor
@AllArgsConstructor
@Builder
public class User extends BaseEntity implements UserDetails {

    /** The NIBL portal user id (UUID) - the same id in every NIBL application. */
    @Column(name = "portal_id", unique = true, length = 36)
    private String portalId;

    @Column(name = "employee_code", length = 50)
    private String employeeCode;

    /** PENDING until the IT Support admin approves. null = created before single sign-on (treated as approved). */
    @Enumerated(EnumType.STRING)
    @Column(length = 20)
    private AccountStatus status;

    /** null = active (rows created before single sign-on). */
    private Boolean active;

    private String firstName;
    private String lastName;

    @Column(unique = true)
    private String email;

    @Column(name="mobile_no")
    private String mobileNo;

    /** Not used any more: people sign in through the NIBL portal. Never sent to the browser. */
    @JsonIgnore
    private String password;

    private String department;
    private String designation;

    @Enumerated(EnumType.STRING)
    private Role role;

    // Automatically delete tickets created by this user
    @OneToMany(mappedBy = "createdBy", cascade = CascadeType.ALL, orphanRemoval = true)
    @JsonIgnore
    @Builder.Default
    private List<Ticket> createdTickets = new ArrayList<>();

    // Unlink tickets where this user was assigned as the engineer
    @OneToMany(mappedBy = "assignedEngineer")
    @JsonIgnore
    @Builder.Default
    private List<Ticket> assignedTickets = new ArrayList<>();

    @Override
    @JsonIgnore
    public Collection<? extends GrantedAuthority> getAuthorities() {
        return List.of(new SimpleGrantedAuthority("ROLE_" + (role == null ? Role.USER : role).name()));
    }

    @JsonIgnore
    public boolean isApproved() {
        return status == null || status == AccountStatus.APPROVED;
    }

    @JsonIgnore
    public boolean isActiveAccount() {
        return active == null || active;
    }

    /** approved | pending | rejected | inactive  (the portal card contract) */
    @JsonIgnore
    public String portalAccess() {
        if (!isActiveAccount()) return "inactive";
        if (status == AccountStatus.REJECTED) return "rejected";
        return isApproved() ? "approved" : "pending";
    }

    @Override
    @JsonIgnore
    public String getUsername() {
        return email;
    }
}
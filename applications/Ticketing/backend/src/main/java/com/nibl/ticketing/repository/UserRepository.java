package com.nibl.ticketing.repository;

import com.nibl.ticketing.entity.User;
import com.nibl.ticketing.enums.Role;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;
import java.util.Optional;

public interface UserRepository
        extends JpaRepository<User, Long> {

    Optional<User> findByEmail(String email);
    long countByRole(Role role);
    List<User> findByRole(Role role);
    boolean existsByEmail(String email);
    Optional<User> findByPortalId(String portalId);
    Optional<User> findByEmailIgnoreCase(String email);
}
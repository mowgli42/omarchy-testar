# snarksentinel-explore

## ADDED Requirements

### Requirement: Nested pointer click changes plugin UI

The live explorer SHALL click nested SnarkSentinel buttons at AT-SPI extents using a nested Wayland virtual pointer. Nested screenshots SHALL show the panel UI after those clicks.

#### Scenario: Apps tab click changes the nested panel
- **Tag:** Validated
- **Given** a nested Hyprland seat with SnarkSentinel summoned on the Posture tab
- **When** the explorer clicks Apps
- **Then** a nested screenshot shows the Apps tab content

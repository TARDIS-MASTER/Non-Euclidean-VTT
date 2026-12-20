"""
ui_manager.py - Centralized UI system for the VTT.

Loads UI definitions from JSON files, creates pygame_gui elements,
and provides a clean API for event handling and element access.
"""
import json
import os
import pygame
import pygame_gui
from typing import Dict, Any, Optional, Callable, List

# Element type constants
ELEMENT_TYPES = {
    "panel": "UIPanel",
    "scroll_container": "UIScrollingContainer",
    "label": "UILabel",
    "button": "UIButton",
    "text_entry": "UITextEntryLine",
    "drop_down": "UIDropDownMenu",
    "text_box": "UITextBox",
    "horizontal_slider": "UIHorizontalSlider",
}

class UIManager:
    """Centralized UI manager that builds UI from JSON definitions."""
    
    def __init__(self, window_size: tuple, theme_path: Optional[str] = None):
        self.window_size = window_size
        self.manager = pygame_gui.UIManager(window_size, theme_path)
        self.elements: Dict[str, pygame_gui.core.UIElement] = {}
        self.element_data: Dict[str, dict] = {}  # Stores metadata from JSON
        self.containers: Dict[str, pygame_gui.core.UIContainer] = {"root": None}
        self.handlers: Dict[str, Callable] = {}  # action_name -> callback
        self._layout_cursors: Dict[str, int] = {}  # container -> y position
    
    def load_definition(self, json_path: str) -> dict:
        """Load UI definition from JSON file."""
        with open(json_path, 'r') as f:
            return json.load(f)
    
    def build_from_json(self, json_path: str, container: str = "root") -> Dict[str, pygame_gui.core.UIElement]:
        """Build UI from JSON definition file."""
        definition = self.load_definition(json_path)
        return self.build_from_dict(definition, container)
    
    def build_from_dict(self, definition: dict, container: str = "root") -> Dict[str, pygame_gui.core.UIElement]:
        """Build UI from a definition dictionary."""
        created = {}
        
        # Handle container creation (panel, scroll_container)
        last_container = container
        if "container" in definition:
            cont_def = definition["container"]
            created.update(self._create_container(cont_def, container))
            last_container = cont_def["id"]
            
            # Handle nested containers (children)
            for child_cont_def in cont_def.get("children", []):
                created.update(self._create_container(child_cont_def, last_container))
                last_container = child_cont_def["id"]  # Use last child as default for elements
        
        # Build elements in order - use last created container as default
        for elem_def in definition.get("elements", []):
            elem = self._create_element(elem_def, last_container)
            if elem:
                elem_id = elem_def["id"]
                created[elem_id] = elem
                self.elements[elem_id] = elem
                # Store container info for scroll area calculation
                elem_data = dict(elem_def)
                elem_data["container"] = last_container
                self.element_data[elem_id] = elem_data
        
        # Post-process: align elements with "align_with" attribute
        self._align_elements()
        
        # After building, update scrollable areas for all scroll containers
        self._update_scroll_areas()
        
        return created
    
    def _align_elements(self):
        """Align elements that have 'align_with' in their definition."""
        for elem_id, elem_data in self.element_data.items():
            align_with = elem_data.get("align_with")
            if align_with:
                target = self.elements.get(align_with)
                elem = self.elements.get(elem_id)
                if target and elem:
                    # Align tops using container-relative coordinates.
                    # (elem.rect is absolute screen space and is not what
                    # pygame_gui uses to position/redraw the element.)
                    elem.set_relative_position(
                        (elem.relative_rect.x, target.relative_rect.y)
                    )
                    # Update layout cursor if needed
                    if elem_data.get("auto_y", False):
                        container = elem_data.get("container")
                        if container:
                            bottom = elem.relative_rect.bottom + elem_data.get("margin", 4)
                            if bottom > self._layout_cursors.get(container, 0):
                                self._layout_cursors[container] = bottom
    
    def _update_scroll_areas(self):
        """Update scrollable area dimensions for all scroll containers based on content."""
        for cont_id, container in self.containers.items():
            # Check if this is a scroll container (has set_scrollable_area_dimensions)
            if hasattr(container, 'set_scrollable_area_dimensions'):
                # Find the layout cursor for this container
                max_y = self._layout_cursors.get(cont_id, 0)
                # Also check child elements for their bottom positions
                for elem_id, elem in self.elements.items():
                    elem_data = self.element_data.get(elem_id, {})
                    # If this element is in this container (or its children)
                    if elem_data.get("container") == cont_id or elem_id in self.containers:
                        bottom = elem.rect.bottom if hasattr(elem, 'rect') else 0
                        if bottom > max_y:
                            max_y = bottom
                
                # Add some padding
                max_y += 20
                
                # Get container width
                width = container.rect.width if hasattr(container, 'rect') else 200
                
                container.set_scrollable_area_dimensions((width, max_y))
    
    def _create_container(self, cont_def: dict, parent_container: str) -> Dict[str, pygame_gui.core.UIElement]:
        """Create a container (panel or scroll_container)."""
        created = {}
        cont_id = cont_def["id"]
        rect = pygame.Rect(cont_def.get("rect", [0, 0, 200, 200]))
        parent = self.containers.get(parent_container)
        
        if cont_def["type"] == "panel":
            elem = pygame_gui.elements.UIPanel(
                relative_rect=rect,
                manager=self.manager,
                container=parent,
                object_id=cont_def.get("object_id"),
            )
        elif cont_def["type"] == "scroll_container":
            elem = pygame_gui.elements.UIScrollingContainer(
                relative_rect=rect,
                manager=self.manager,
                container=parent,
                object_id=cont_def.get("object_id"),
            )
        else:
            raise ValueError(f"Unknown container type: {cont_def['type']}")
        
        self.containers[cont_id] = elem
        self._layout_cursors[cont_id] = cont_def.get("layout_start_y", 0)
        created[cont_id] = elem
        self.elements[cont_id] = elem
        return created
    
    def _create_element(self, elem_def: dict, container: str) -> Optional[pygame_gui.core.UIElement]:
        """Create a single UI element from definition."""
        elem_type = elem_def["type"]
        elem_id = elem_def["id"]
        rect = pygame.Rect(elem_def.get("rect", [0, 0, 100, 30]))
        parent = self.containers.get(container)
        
        # Auto-layout support: if rect has "auto_y": true, use layout cursor
        if elem_def.get("auto_y", False):
            y = self._layout_cursors.get(container, 0)
            rect.y = y
            self._layout_cursors[container] = y + rect.height + elem_def.get("margin", 4)
        
        kwargs = {
            "relative_rect": rect,
            "manager": self.manager,
            "container": parent,
        }
        
        if "object_id" in elem_def:
            kwargs["object_id"] = elem_def["object_id"]
        if "tool_tip_text" in elem_def:
            kwargs["tool_tip_text"] = elem_def["tool_tip_text"]
        
        try:
            if elem_type == "label":
                kwargs["text"] = elem_def.get("text", "")
                elem = pygame_gui.elements.UILabel(**kwargs)
            
            elif elem_type == "button":
                kwargs["text"] = elem_def.get("text", "")
                elem = pygame_gui.elements.UIButton(**kwargs)
            
            elif elem_type == "text_entry":
                kwargs["initial_text"] = elem_def.get("initial_text", "")
                elem = pygame_gui.elements.UITextEntryLine(**kwargs)
            
            elif elem_type == "drop_down":
                kwargs["options_list"] = elem_def.get("options", [])
                kwargs["starting_option"] = elem_def.get("starting_option", "")
                elem = pygame_gui.elements.UIDropDownMenu(**kwargs)
            
            elif elem_type == "text_box":
                kwargs["html_text"] = elem_def.get("html_text", "")
                elem = pygame_gui.elements.UITextBox(**kwargs)
            
            elif elem_type == "horizontal_slider":
                kwargs["start_value"] = elem_def.get("start_value", 50)
                kwargs["value_range"] = elem_def.get("value_range", [0, 100])
                elem = pygame_gui.elements.UIHorizontalSlider(**kwargs)
            
            elif elem_type == "scroll_container":
                # Scroll container is created as a container, not an element
                # This should be handled in _create_container
                print(f"Warning: scroll_container should be in container section, not elements: {elem_id}")
                return None
            
            else:
                print(f"Warning: Unknown element type '{elem_type}' for {elem_id}")
                return None
            
            # Handle visibility
            if not elem_def.get("visible", True):
                elem.hide()
            
            return elem
        
        except Exception as e:
            print(f"Error creating element {elem_id} ({elem_type}): {e}")
            return None
    
    def register_handler(self, action_name: str, callback: Callable):
        """Register a callback for a named action."""
        self.handlers[action_name] = callback
    
    def register_handlers(self, handlers: Dict[str, Callable]):
        """Register multiple handlers at once."""
        self.handlers.update(handlers)
    
    def get_element(self, elem_id: str) -> Optional[pygame_gui.core.UIElement]:
        """Get a UI element by ID."""
        return self.elements.get(elem_id)
    
    def get_elements_by_prefix(self, prefix: str) -> Dict[str, pygame_gui.core.UIElement]:
        """Get all elements whose ID starts with prefix."""
        return {k: v for k, v in self.elements.items() if k.startswith(prefix)}
    
    def set_element_text(self, elem_id: str, text: str):
        """Set text on a label, button, or text entry."""
        elem = self.elements.get(elem_id)
        if elem and hasattr(elem, 'set_text'):
            elem.set_text(text)
    
    def get_element_text(self, elem_id: str) -> str:
        """Get text from a text entry or text box."""
        elem = self.elements.get(elem_id)
        if elem and hasattr(elem, 'get_text'):
            return elem.get_text()
        return ""
    
    def show_element(self, elem_id: str):
        elem = self.elements.get(elem_id)
        if elem:
            elem.show()
    
    def hide_element(self, elem_id: str):
        elem = self.elements.get(elem_id)
        if elem:
            elem.hide()
    
    def enable_element(self, elem_id: str):
        elem = self.elements.get(elem_id)
        if elem and hasattr(elem, 'enable'):
            elem.enable()
    
    def disable_element(self, elem_id: str):
        elem = self.elements.get(elem_id)
        if elem and hasattr(elem, 'disable'):
            elem.disable()
    
    def process_event(self, event: pygame.event.Event) -> bool:
        """Process a pygame event through the UI manager and call registered handlers."""
        # Let pygame_gui process first
        self.manager.process_events(event)
        
        # Handle button presses
        if event.type == pygame.USEREVENT:
            if event.user_type == pygame_gui.UI_BUTTON_PRESSED:
                elem_id = self._get_element_id(event.ui_element)
                if elem_id:
                    action = self.element_data.get(elem_id, {}).get("action")
                    if action and action in self.handlers:
                        self.handlers[action](event)
                        return True
                    # Also try elem_id as action name
                    if elem_id in self.handlers:
                        self.handlers[elem_id](event)
                        return True
            
            elif event.user_type == pygame_gui.UI_DROP_DOWN_MENU_CHANGED:
                elem_id = self._get_element_id(event.ui_element)
                if elem_id:
                    action = self.element_data.get(elem_id, {}).get("action")
                    if action and action in self.handlers:
                        self.handlers[action](event)
                        return True
        
        return False
    
    def _get_element_id(self, element: pygame_gui.core.UIElement) -> Optional[str]:
        """Find element ID from element reference."""
        for eid, elem in self.elements.items():
            if elem is element:
                return eid
        return None
    
    def update(self, dt: float):
        """Update the UI manager."""
        self.manager.update(dt)
    
    def draw(self, surface: pygame.Surface):
        """Draw all UI elements."""
        self.manager.draw_ui(surface)
    
    def set_window_size(self, size: tuple):
        """Handle window resize."""
        self.window_size = size
        self.manager.set_window_resolution(size)


def create_ui_manager(window_size: tuple, definition_path: str, 
                      handlers: Dict[str, Callable] = None) -> UIManager:
    """Convenience function to create and build a UI manager."""
    ui = UIManager(window_size)
    ui.build_from_json(definition_path)
    if handlers:
        ui.register_handlers(handlers)
    return ui
import re
from typing import Any, Dict


JSONDict = Dict[str, Any]


class InputError(Exception):
    pass


class TemplateError(Exception):
    pass


def type_matches(value: Any, expected_type: str) -> bool:
    """Checks whether value has the type expected_type.

    Notes
    -----
    Allowed types T are: `str`, `int`, `float`, `complex`, `bool`,
    as well as `List[T]`.

    Returns
    -------
    True if value has the type expected_type, otherwise False.

    Raises
    ------
    ValueError
        If expected_type is not among the allowed types.
    """
    allowed_basic_types = ['str', 'int', 'float', 'complex', 'bool']
    allowed_list_types = ['List[{}]'.format(t) for t in allowed_basic_types]
    allowed_types = allowed_basic_types + allowed_list_types

    # first verify whether expected_type is allowed
    if expected_type not in allowed_types:
        raise ValueError('could not recognize expected_type: {}'.format(expected_type))

    expected_type_is_list = re.match(r"^List\[\w+\]$", expected_type) is not None

    if expected_type_is_list:
        # make sure that value is actually a list
        if not type(value).__name__ == 'list':
            return False

        # iterate over each element of the list
        # and check whether it matches T
        list_element_type = re.search(r"^List\[(\w+)\]$", expected_type).group(1)
        for element in value:
            # consider replacing type(element).__name__
            # by isinstance but mind that isinstance(element, list_element_type)
            # will not work since list_element_type is a string
            # so if you go this route, there needs to be an extra translation layer
            if not type(element).__name__ == list_element_type:
                return False

        return True
    else:
        # expected type is a basic type
        # this is the simpler case
        return type(value).__name__ == expected_type


def validate_node(input_dict: JSONDict, template_dict: JSONDict) -> JSONDict:
    """Validate a node.

    A node is either the root of the input or it is a section.  The node can
    contain keywords or other sections which we traverse recursively.

    Parameters
    ----------
    input_dict: JSONDict
        Contains the input to be checked.
    template_dict: JSONDict
        Contains the input template to be checked against.

    Returns
    -------
    input_dict: JSONDict
        This function modifies input_dict (e.g. fills in defaults).

    Raises
    ------
    InputError
        This signals an error in the input that is to be parsed.
    TemplateError
        This signals an error in the input template.
    """
    # Get template keywords and sections
    template_keywords = template_dict.get('keywords', [])
    template_sections = template_dict.get('sections', [])
    
    # Create lookup dictionaries for easier access
    template_keyword_dict = {kw['keyword']: kw for kw in template_keywords}
    template_section_dict = {sec['section']: sec for sec in template_sections}
    
    # Get all template keyword and section names
    template_keyword_names = set(template_keyword_dict.keys())
    template_section_names = set(template_section_dict.keys())
    
    # Validate keywords
    for keyword_name, keyword_template in template_keyword_dict.items():
        if keyword_name in input_dict:
            # Keyword exists, validate its type
            if 'type' in keyword_template:
                expected_type = keyword_template['type']
                actual_value = input_dict[keyword_name]
                if not type_matches(actual_value, expected_type):
                    raise InputError(f"keyword '{keyword_name}' has wrong type")
        else:
            # Keyword doesn't exist, check if it's required or has default
            if keyword_template.get('required', False):
                raise InputError(f"required keyword '{keyword_name}' is missing")
            elif 'default' in keyword_template:
                # Fill in default value
                input_dict[keyword_name] = keyword_template['default']
    
    # Validate sections
    for section_name, section_template in template_section_dict.items():
        if section_name in input_dict:
            # Section exists, validate it recursively
            if not isinstance(input_dict[section_name], dict):
                raise InputError(f"section '{section_name}' must be a dictionary")
            validate_node(input_dict[section_name], section_template)
        else:
            # Section doesn't exist, check if it's required
            if section_template.get('required', False):
                raise InputError(f"required section '{section_name}' is missing")
    
    # Check for unexpected keys in input
    input_keys = set(input_dict.keys())
    expected_keys = template_keyword_names | template_section_names
    unexpected_keys = input_keys - expected_keys
    
    if unexpected_keys:
        unexpected_key = next(iter(unexpected_keys))
        raise InputError(f"unexpected keyword or section '{unexpected_key}'")
    
    return input_dict


def check_predicates_node(input_dict: JSONDict,
                          input_dict_node: JSONDict,
                          template_dict_node: JSONDict) -> None:
    """Check keyword predicates in a node.

    A node is either the root of the input or it is a section.  The node can
    contain keywords or other sections which we traverse recursively.

    This function does not modify input arguments.

    Parameters
    ----------
    input_dict: JSONDict
        Contains the entire input tree.
    input_dict_node: JSONDict
        Contains the input to be checked: only current node.
    template_dict: JSONDict
        Contains the input template which holds the predicates.

    Raises
    ------
    InputError
        This signals an error in the input that is to be parsed.
    TemplateError
        This signals an error in the input template.
    """
    input_sections = [x for x in input_dict_node if type(input_dict_node[x]).__name__ == 'dict']
    input_keywords = list(filter(lambda x: x not in input_sections, input_dict_node.keys()))

    if 'sections' in template_dict_node:
        template_sections = [x['section'] for x in template_dict_node['sections']]
    else:
        template_sections = []

    # go through the predicates
    for keyword in input_keywords:
        template_keyword = list(filter(lambda x: x['keyword'] == keyword, template_dict_node['keywords']))[0]
        # this value is used by eval() so we skip E841 warning of flake8
        value = input_dict_node[keyword]  # noqa
        if 'predicates' in template_keyword:
            for predicate in template_keyword['predicates']:
                try:
                    r = eval(predicate)
                except (SyntaxError, NameError):
                    raise TemplateError("error in predicate '{}' in keyword '{}'".format(predicate, keyword))
                if not r:
                    raise InputError('predicate "{}" failed in keyword "{}"'.format(predicate, keyword))

    # if this node contains sections, we descend into these and verify these in turn
    for section in template_sections:
        input_section = input_dict_node[section]
        template_section = list(filter(lambda x: x['section'] == section, template_dict_node['sections']))[0]
        check_predicates_node(input_dict, input_section, template_section)
